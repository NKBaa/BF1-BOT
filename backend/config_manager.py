from __future__ import annotations

import re
from pathlib import Path

from .common import atomic_bytes, decode_text

DEFAULT_CONFIG = """[Player]
#是否启用全解
UnlockAll=1
#游戏内id
Name=Player

#默认匹配模式
[Match]
Mode=Conquest0

[Bots]
#人机数量
Count=128
#允许人机使用刺刀
BayonetCharge=1
#别动
ManualGroundRoute=1

[Progression]
XPPerRank=10000
MaxRank=100

[Network]
Enable60Hz=0
"""
MODES = ("Conquest0", "Breakthrough0", "BreakthroughLarge0", "Domination0", "Rush0",
         "TeamDeathMatch0", "Possession0", "AirAssault")
PRESETS = [dict(name=name, Count=count, BayonetCharge=1, Enable60Hz=hz)
           for name, count, hz in (("轻量", 24, 0), ("标准", 64, 0), ("大战场", 128, 0),
                                   ("刺刀混战", 64, 0), ("极限 60Hz", 255, 1))]
FIELDS = {"Name": "Player", "UnlockAll": "Player", "Mode": "Match", "Count": "Bots",
          "BayonetCharge": "Bots", "ManualGroundRoute": "Bots", "XPPerRank": "Progression",
          "MaxRank": "Progression", "Enable60Hz": "Network"}
# Alpha compatibility fields can round-trip non-negative signed 32-bit values.
CONFIG_MAXIMUMS = {"Count": 255, "XPPerRank": 2**31 - 1, "MaxRank": 2**31 - 1}
INI_SETTING = re.compile(r"(\s*([^=\s#;]+)\s*=\s*)([^\r\n]*?)(\s+[;#].*)?(\r?\n)?$")
ENGINE = {"draw_fps": "PerfOverlay.DrawFps", "max_fps": "GameTime.MaxVariableFps",
          "dx12": "GstRender.Dx12Enabled", "fullscreen": "Window.FullscreenMode"}


def integer(value, minimum, maximum):
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float) and not value.is_integer():
        raise ValueError("请输入整数")
    number = int(value)
    if not minimum <= number <= maximum:
        raise ValueError(f"数值必须在 {minimum}–{maximum} 之间")
    return number


def update_ini(text, values):
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    section = ""
    found = set()
    for index, line in enumerate(lines):
        header = re.match(r"\s*\[([^]]+)\]", line)
        if header:
            section = header[1]
        match = INI_SETTING.match(line)
        if match and match[2] in values and FIELDS.get(match[2]) == section:
            key = match[2]
            lines[index] = match[1] + str(values[key]) + (match[4] or "") + (match[5] or "")
            found.add(key)
    for key in values.keys() - found:
        target = FIELDS[key]
        header_index = next((i for i, line in enumerate(lines)
                             if re.match(r"\s*\[" + re.escape(target) + r"\]", line)), None)
        if header_index is None:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += newline
            lines.extend([newline + f"[{target}]" + newline, f"{key}={values[key]}" + newline])
        else:
            if not lines[header_index].endswith("\n"):
                lines[header_index] += newline
            lines.insert(header_index + 1, f"{key}={values[key]}" + newline)
    return "".join(lines)


class ConfigManager:
    def __init__(self, settings, mode):
        self.settings, self.mode = settings, mode

    def path(self):
        return self.mode.config_path()

    def read(self):
        path = self.path()
        text = decode_text(path.read_bytes())[0] if path.exists() else DEFAULT_CONFIG
        result, section = {}, ""
        for line in text.splitlines():
            header = re.match(r"\s*\[([^]]+)\]", line)
            if header:
                section = header[1]
            match = INI_SETTING.match(line)
            if match and FIELDS.get(match[2]) == section:
                result[match[2]] = match[3].strip()
        defaults = dict(Name="Player", UnlockAll=1, Mode="Conquest0", Count=128,
                        BayonetCharge=1, ManualGroundRoute=1, XPPerRank=10000,
                        MaxRank=100, Enable60Hz=0)
        result = {**defaults, **result}
        for key in ("UnlockAll", "Count", "BayonetCharge", "ManualGroundRoute", "XPPerRank", "MaxRank", "Enable60Hz"):
            try:
                result[key] = int(result[key])
            except ValueError:
                result[key] = defaults[key]
        result.update(locale=self.settings.get("locale", "zh_TW"), draw_fps=0, max_fps=0,
                      dx12=0, fullscreen=2, preset=self.settings.get("preset", 2))
        game = self.mode.game_dir(optional=True)
        engine = game / "user.cfg" if game else None
        if engine and engine.exists():
            user_text = decode_text(engine.read_bytes())[0]
            for key, command in ENGINE.items():
                matches = re.findall(r"^\s*" + re.escape(command) + r"\s+(\d+)", user_text, re.M | re.I)
                if matches:
                    result[key] = int(matches[-1])
        return result

    def save(self, values):
        unknown = set(values) - set(FIELDS) - set(ENGINE) - {"locale", "confirm_route"}
        if unknown:
            raise ValueError("未知配置字段 " + ", ".join(sorted(unknown)))
        current = self.read()
        config = {}
        for key in FIELDS.keys() & values.keys():
            value = values[key]
            if key == "Name":
                value = str(value).strip()
                if not re.fullmatch(r"[A-Za-z0-9_\- .]{1,32}", value):
                    raise ValueError("游戏昵称需为 1–32 位英文、数字、空格、下划线或连字符")
            elif key == "Mode":
                if value not in MODES:
                    raise ValueError("不支持的匹配模式")
            else:
                maximum = CONFIG_MAXIMUMS.get(key, 1)
                value = integer(value, 0, maximum)
            if key == "ManualGroundRoute" and value == 0 and not values.get("confirm_route"):
                raise ValueError("修改地面寻路保护需要二次确认")
            config[key] = value
        if "locale" in values and values["locale"] not in ("zh_TW", "zh_CN", "en_US"):
            raise ValueError("不支持的语言")
        engine_values = {key: integer(values[key], 0, 1000 if key == "max_fps" else 2 if key == "fullscreen" else 1)
                         for key in ENGINE.keys() & values.keys()}
        game = self.mode.game_dir(optional=True)
        if engine_values and not game:
            raise ValueError("请先选择游戏目录再设置画质参数")
        path = self.path()
        text, encoding = decode_text(path.read_bytes()) if path.exists() else (DEFAULT_CONFIG, "utf-8")
        if config:
            atomic_bytes(path, update_ini(text, config).encode(encoding))
        if engine_values:
            engine_path = game / "user.cfg"
            text, encoding = decode_text(engine_path.read_bytes()) if engine_path.exists() else ("", "utf-8")
            newline = "\r\n" if "\r\n" in text else "\n"
            for key, value in engine_values.items():
                pattern = re.compile(r"^(\s*" + re.escape(ENGINE[key]) + r"\s+)(\S+)(.*)$", re.M | re.I)
                if pattern.search(text):
                    text = pattern.sub(lambda m: m[1] + str(value) + m[3], text)
                else:
                    text = text.rstrip("\r\n") + newline + ENGINE[key] + " " + str(value) + newline
            atomic_bytes(engine_path, text.encode(encoding))
        settings = {}
        if "locale" in values:
            settings["locale"] = values["locale"]
        if any(key in config and config[key] != current[key] for key in ("Count", "BayonetCharge", "Enable60Hz")):
            settings["preset"] = -1
        if settings:
            self.settings.set(**settings)
        return self.read()

    def preset(self, index):
        index = integer(index, 0, 4)
        self.save({key: value for key, value in PRESETS[index].items() if key != "name"})
        self.settings.set(preset=index)
        return self.read()

    def recommended(self):
        self.save(dict(Count=128, UnlockAll=1, BayonetCharge=1, ManualGroundRoute=1,
                       XPPerRank=10000, MaxRank=100, Enable60Hz=0,
                       Mode="Conquest0", locale="zh_TW"))
        self.settings.set(preset=2)
        return self.read()
