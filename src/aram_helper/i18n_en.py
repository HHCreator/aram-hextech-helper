"""界面文字的英文（见 i18n.py）。键是源码里的中文原文，值是英文；模板里的 {变量}、%s 两边要一样。

按模块分组。用词和 ARAMKit 英文站（aramkit.com）一致：Win rate、Pick rate、Win lift、Stage 1~4、
Core item build、Starter items、Boots、Later items、ARAM balance。
tests/test_i18n.py 检查：每一句都有英文、英文里没有中文、变量两边一样、没有用不到的英文。
"""

EN: dict[str, str] = {
    # ---- 通用 ----
    "、": ", ",
    "；": "; ",
    "和": " and ",
    "{host}：{reason}": "{host}: {reason}",
    "{name}：{value}": "{name}: {value}",
    "出错了：{error}": "Error: {error}",
    "未知": "unknown",
    "关闭": "Close",
    "取消": "Cancel",
    "海克斯大乱斗助手": "ARAM Mayhem Helper",
    "没能记下选的语言：%s": "Couldn't save the language choice: %s",

    # ---- data/aramkit.py ----
    "连接超时": "connection timed out",
    "等待数据超时": "timed out waiting for data",
    "连不上": "can't connect",
    "网络出错": "network error",
    "{reason}（{detail}）": "{reason} ({detail})",
    "HTTP 404（没有这个文件）": "HTTP 404 (no such file)",
    "返回的不是数据（可能被网络拦截了）": "the response isn't data (maybe blocked by the network)",
    "数据地址 %s 恢复正常": "Data host %s is working again",
    "数据地址 %s 出错：%s": "Data host %s failed: %s",
    "（{ms} ms）": " ({ms} ms)",
    "ARAMKit 数据地址：%s%s": "ARAMKit data host: %s%s",
    "ARAMKit 数据地址改用 %s%s": "ARAMKit data host switched to %s%s",
    "ARAMKit 没有这份数据（HTTP 404）：{path}": "ARAMKit has no such data (HTTP 404): {path}",
    "出错": "failed",
    "数据地址都连不上（{detail}）": "can't reach any data host ({detail})",
    "数据地址连不上（{detail}）": "can't reach the data host ({detail})",
    "{error}，每 {seconds} 秒自动重试": "{error}; retrying every {seconds} s",
    "出错（{error}）": "failed ({error})",
    "ARAMKit 数据更新到 %s，旧版本的 %d 个文件已从内存里清掉":
        "ARAMKit data updated to %s; dropped %d files of the old version from memory",
    "数据地址：": "Data hosts:",
    "成功 {ok} 次，失败 {failed} 次": "{ok} succeeded, {failed} failed",
    "最近成功 {time}（{ms} ms）": "last success {time} ({ms} ms)",
    "最近失败 {time}：{error}": "last failure {time}: {error}",
    "还没用过": "not used yet",
    "  ← 正在用": "  <- in use",
    "最近一次加载失败：{error}": "Last load failed: {error}",
    "检查 ARAMKit 新版本失败，继续使用 %s": "Couldn't check for new ARAMKit data, still using %s",
    "ARAMKit 没有 {locale} 的名称数据": "ARAMKit has no names in {locale}",
    "versions.json 格式不对": "versions.json has an unexpected format",
    "versions.json 缺少数据路径": "versions.json has no data path",

    # ---- data/models.py ----
    "棱彩": "Prismatic",
    "黄金": "Gold",
    "白银": "Silver",
    "造成伤害": "Damage dealt",
    "承受伤害": "Damage taken",
    "技能急速": "Ability haste",
    "攻击速度": "Attack speed",
    "能量回复": "Energy regen",
    "治疗效果": "Healing",
    "护盾效果": "Shielding",
    "韧性": "Tenacity",
    "暴击": "Crit",
    "战士": "Bruiser",
    "特效": "On-hit",
    "坦克": "Tank",
    "穿甲": "Lethality",
    "混伤": "Hybrid",
    "功能": "Utility",

    # ---- game/augment_watcher.py ----
    "简体中文": "Simplified Chinese",
    "繁体中文": "Traditional Chinese",
    "英文": "English",
    "日文": "Japanese",
    "韩文": "Korean",
    "葡萄牙文": "Portuguese",
    "已关闭（主窗口里勾选“对局中在海克斯卡片上显示评级”后开始识别）":
        "Off (tick \"Show ratings on augment cards in game\" in the main window to start)",
    "文字识别不可用：%s": "Text recognition unavailable: %s",
    "文字识别引擎已加载：%s（%.1f 秒）": "Text recognition engine loaded: %s (%.1f s)",
    "读取 %s 海克斯名称失败：%s": "Couldn't load %s augment names: %s",
    "海克斯名称已加载：%d 个（%s）": "Augment names loaded: %d (%s)",
    "查询等级失败：%s": "Couldn't get the level: %s",
    "上一次选的海克斯（按鼠标位置推测）：%s": "Previous augment pick (guessed from the mouse): %s",
    "第 %d 次选择海克斯%s": "Augment pick %d%s",
    "（{level} 级）": " (level {level})",
    "查询装备失败：%s": "Couldn't get items: %s",
    "查询自己的窗口位置失败：%s": "Couldn't locate the helper's own windows: %s",
    "海克斯联动数据加载失败：%s": "Couldn't load augment synergy data: %s",
    "海克斯识别：%s": "Augment recognition: %s",
    "认出海克斯：%s": "Recognized augments: %s",
    "找不到游戏窗口（请把游戏设成无边框或窗口模式）": "Game window not found (set the game to borderless or windowed)",
    "游戏不在前台，暂停识别": "Game isn't in front, recognition paused",
    "暂时认不了{language}的海克斯名称，请把游戏语言改成中文或英文":
        "Can't read {language} augment names yet; switch the game to English or Chinese",
    "文字识别不可用：{error}": "Text recognition unavailable: {error}",
    "ARAMKit 数据加载失败：{error}": "Couldn't load ARAMKit data: {error}",
    "还不知道你用的英雄": "Don't know your champion yet",
    "截图失败：{error}": "Screenshot failed: {error}",
    "截到的画面是黑的，请把游戏设成无边框模式": "The screenshot is black; set the game to borderless",
    "[单独识别第 {position} 张] {text}": "[card {position} read alone] {text}",
    "第 %d 张卡没认出来，单独识别读到：%s": "Card %d not recognized; reading it alone gave: %s",
    "（没有文字）": "(no text)",
    "第 %d 张卡单独识别认出：%s": "Card %d recognized when read alone: %s",

    # ---- game/champ_select.py ----
    "我的": "Me",
    "替补": "Bench",
    "队友": "Team",
    "英雄 {id}": "Champion {id}",

    # ---- game/guide.py ----
    "英雄攻略加载失败：%s": "Couldn't load champion guide: %s",
    "%s 的出装数据加载失败：%s": "Couldn't load build data for %s: %s",

    # ---- game/lcu.py ----
    "连接客户端失败：{error}": "Couldn't connect to the client: {error}",
    "客户端返回 HTTP {status}：{path}": "Client returned HTTP {status}: {path}",

    # ---- game/watcher.py ----
    "客户端已连接，等待进入选人": "Client connected, waiting for champ select",
    "在房间里，等待进入选人": "In lobby, waiting for champ select",
    "正在排队": "In queue",
    "找到对局，等待接受": "Match found, waiting for accept",
    "对局进行中": "In game",
    "正在进入游戏": "Loading into the game",
    "等待重新连接": "Waiting to reconnect",
    "对局结束": "Game over",
    "已连接客户端，端口 %s（来源 %s）": "Connected to the client, port %s (from %s)",
    "客户端语言：%s": "Client language: %s",
    "未检测到英雄联盟客户端，请先启动客户端并登录": "League client not found; start the client and log in",
    "客户端阶段：%s": "Client phase: %s",
    "客户端连接断开：%s": "Lost connection to the client: %s",
    "与客户端的连接断开了，正在重新查找": "Lost connection to the client, looking for it again",
    "正在进入选人": "Entering champ select",
    "ARAMKit 数据加载失败，会自动重试（原因见主窗口）":
        "Couldn't load ARAMKit data, will retry (see the main window for why)",
    "选人中": "Champ select",
    "选人中（不是海克斯大乱斗，数据仅供参考）": "Champ select (not ARAM Mayhem, stats are only a rough guide)",

    # ---- priority.py ----
    "低优先级": "low priority",
    "设置进程优先级失败：%s": "Couldn't set process priority: %s",
    "效率模式": "efficiency mode",

    # ---- shortcuts.py ----
    "桌面": "Desktop",
    "开始菜单": "Start menu",
    "找不到桌面和开始菜单的位置：%s": "Can't find the Desktop and Start menu folders: %s",
    "现在是从源码运行的，没有可以指向的程序": "Running from source, there is no program to point to",
    "找不到{place}的位置": "Can't find the {place} folder",
    "{place}上原来的“{name}”删不掉：{error}": "Can't delete the old \"{name}\" on the {place}: {error}",
    "没能在{place}创建快捷方式：{link}": "Couldn't create a shortcut on the {place}: {link}",
    "{place}的快捷方式建好了，但读回来不是指向这个程序：{link}":
        "Created the {place} shortcut, but it doesn't point to this program: {link}",
    "{place}的快捷方式删不掉：{error}": "Can't delete the {place} shortcut: {error}",
    "{app} - 快捷方式": "{app} - Shortcuts",
    "现在是从源码运行的，没有可以指向的程序，没有创建快捷方式。":
        "Running from source, there is no program to point to. No shortcut created.",
    "已经在{places}创建了快捷方式“{app}”。": "Created the \"{app}\" shortcut on the {places}.",
    "以后双击桌面上的图标，或者按 Win 键搜索“海克斯”就能打开，不用再进这个文件夹。":
        "From now on, double-click the desktop icon or press Win and search \"ARAM\" to open it, "
        "no need to come to this folder.",
    "想固定到任务栏：打开助手后，右键任务栏上它的图标，选“固定到任务栏”。":
        "To pin it to the taskbar: open the helper, right-click its taskbar icon and choose \"Pin to taskbar\".",
    "有地方没建好：": "Some shortcuts weren't created:",
    "现在打开助手吗？": "Open the helper now?",
    "打开助手": "Open helper",

    # ---- ui/app.py ----
    "轮询出错": "Polling failed",
    "海克斯识别出错": "Augment recognition failed",
    "打开主窗口": "Open main window",
    "显示小窗": "Show small window",
    "把最小化或关掉的小窗重新显示出来": "Show the small window again after minimizing or closing it",
    "选人时显示英雄强度": "Show champion tiers in champ select",
    "对局中显示出装和加点": "Show build and skills in game",
    "对局中显示海克斯评级": "Show augment ratings in game",
    "海克斯评级下显示联动": "Show synergies under augment ratings",
    "快捷方式": "Shortcuts",
    "桌面快捷方式": "Desktop shortcut",
    "开始菜单快捷方式": "Start menu shortcut",
    "检查更新…": "Check for updates…",
    "卸载…": "Uninstall…",
    "退出": "Quit",
    "还在后台运行。单击托盘图标打开主窗口，右键可以退出。":
        "Still running in the background. Click the tray icon to open the main window, right-click to quit.",
    "查看快捷方式失败：%s": "Couldn't check shortcuts: %s",
    "已在%s创建快捷方式：%s": "Created shortcut on %s: %s",
    "已删掉%s的快捷方式": "Deleted the %s shortcut",
    "%s快捷方式没弄好：%s": "%s shortcut failed: %s",
    "{error}\n\n也可以右键 AramHexHelper.exe →“发送到”→“桌面快捷方式”。":
        "{error}\n\nYou can also right-click AramHexHelper.exe -> \"Send to\" -> \"Desktop (create shortcut)\".",
    "已从 v%s 更新到 v%s": "Updated from v%s to v%s",
    "已更新到 v{version}": "Updated to v{version}",
    "卸载": "Uninstall",
    "现在是从源码运行的，没有要卸载的程序文件夹。\n（用 pip 装的可以运行 py -m pip uninstall aram-hextech-helper）":
        "Running from source, there is no program folder to uninstall.\n"
        "(If you installed with pip, run py -m pip uninstall aram-hextech-helper)",
    "要卸载{app}吗？\n\n程序会先退出，然后删除程序文件：\n{folder}\n\n"
    "同时清理 Windows 记下的托盘图标、通知设置等记录（只限本程序）。\n不会动英雄联盟的任何文件；你导出的诊断文件也不会删。":
        "Uninstall {app}?\n\nThe helper quits first, then deletes its program files:\n{folder}\n\n"
        "It also clears what Windows remembers about it (tray icon, notification settings and so on, "
        "only for this program).\nNo League of Legends files are touched; diagnostics files you exported are kept.",
    "卸载{app}": "Uninstall {app}",
    "启动卸载失败：%s": "Couldn't start the uninstaller: %s",
    "没能启动卸载：{error}\n\n可以先退出程序，再双击程序文件夹里的“卸载.bat”。":
        "Couldn't start the uninstaller: {error}\n\n"
        "Quit the helper, then double-click \"卸载.bat\" (uninstall) in the program folder.",
    "开始卸载，程序退出": "Uninstalling, quitting",
    "换成 {language} 要重启助手，现在重启吗？\n（选“稍后”就下次打开时再换）":
        "Switching to {language} restarts the helper. Restart now?\n(Choose \"Later\" to switch next time it opens)",
    "下次打开助手时换成 %s": "Will switch to %s next time the helper opens",
    "重启失败：%s": "Restart failed: %s",
    "没能重启：{error}\n请从托盘菜单退出，再重新打开助手。":
        "Couldn't restart: {error}\nQuit from the tray menu and open the helper again.",
    "重启助手": "Restarting the helper",
    "程序已启动（%s）": "Helper started (%s)",
    "已设为%s：游戏要用 CPU 时先让游戏用": "Set to %s: the game gets the CPU first when it needs it",
    "下载云顶之弈助手…": "Download TFT Helper…",
    "云顶之弈的阵容推荐小窗（只有中文）现在是单独的软件，点这里打开它的下载页":
        "The team comp overlay for Teamfight Tactics (Chinese only) is now a separate app. Opens its download page",
    "已打开云顶之弈助手的下载页": "Opened the TFT Helper download page",

    # ---- tft_moved.py（TftHelper.exe：云顶之弈助手已单独发布的提示）----
    "云顶之弈助手": "TFT Helper",
    "云顶之弈助手现在是单独的软件，不再和海克斯大乱斗助手放在一起。\n"
    "到它的下载页下载 TftHelper-版本号-win64.zip，解压后打开里面的 TftHelper.exe。以前选的段位会接着用。":
        "The TFT Helper is now a separate app and no longer comes with the ARAM Mayhem Helper.\n"
        "Download TftHelper-<version>-win64.zip from its download page, unzip it and open TftHelper.exe. "
        "The rank filter you picked carries over.",

    # ---- ui/augment_overlay.py ----
    "已有": "Owned",
    "装备": "Items",
    "海克斯": "Augs",
    "通用数据": "All champs",
    "样本少": "Low sample",
    "阶段 {stage}": "Stage {stage}",
    "本阶段": "This stage",
    "全阶段": "All stages",
    "海克斯评级": "Augment ratings",
    "这张没认出来": "Couldn't read this card",
    "{stage}：暂无数据": "{stage}: no data",
    "暂无数据": "No data",

    # ---- ui/diagnostics.py ----
    "海克斯助手诊断": "ARAM-helper-diagnostics",
    "诊断信息.txt": "diagnostics.txt",
    "海克斯截图.png": "augment-screenshot.png",

    # ---- ui/main_window.py ----
    "能打开 aramkit.com 或 aramkit.cn 其中一个网站就能用，程序会自动换着试；都打不开时请检查网络或代理设置":
        "It works if either aramkit.com or aramkit.cn opens; the helper tries both. "
        "If neither opens, check your network or proxy settings",
    "每次都要打开文件夹才能启动？在桌面放一个快捷方式，以后双击图标就能打开。":
        "Opening the folder every time? Put a shortcut on the desktop and just double-click it.",
    "桌面上的“海克斯大乱斗助手”打开的是另一个文件夹里的程序（可能是旧版本）。改成打开这一个吗？":
        "The \"ARAM Mayhem Helper\" on the desktop opens a copy in another folder (maybe an old version). "
        "Point it to this one?",
    "已在桌面创建“海克斯大乱斗助手”，以后双击它就能打开。":
        "Created \"ARAM Mayhem Helper\" on the desktop. Double-click it to open the helper.",
    "客户端": "Client",
    "阶段": "Phase",
    "游戏语言": "Game language",
    "我的英雄": "My champion",
    "海克斯识别": "Augments",
    "这局已选": "Picked this game",
    "识别到的文字": "Text read",
    "数据": "Data",
    "不支持": "not supported",
    "{language}（{code}）": "{language} ({code})",
    "检查更新": "Check for updates",
    "看看 GitHub 上有没有新版本（只在点的时候联网）":
        "See if GitHub has a new version (only goes online when you click)",
    "创建桌面快捷方式": "Create desktop shortcut",
    "这次不再提示（以后可以在下面“快捷方式”里勾选）": "Don't show again this time (you can tick it under \"Shortcuts\" below)",
    "当前状态": "Status",
    "小窗": "Small windows",
    "选人时显示英雄强度、平衡调整、召唤师技能和加点":
        "Champ select: show champion tiers, ARAM balance, summoner spells and skill order",
    "对局中显示出装和加点小窗": "In game: show the build and skill order window",
    "对局中在海克斯卡片上显示评级（游戏需要无边框模式）": "In game: show ratings on augment cards (game must be borderless)",
    "评级下面显示和装备、海克斯的联动（已有的 / 可以去配的）":
        "Show synergies with items and augments under the ratings (owned / worth getting)",
    "身上的装备从游戏的只读接口取；这局选了哪张海克斯按选择界面关掉前鼠标停在哪张卡上推测":
        "Items come from the game's read-only API; the augment you picked is guessed from where the mouse was "
        "when the pick screen closed",
    "开始菜单（按 Win 键搜“海克斯”就能找到）": "Start menu (press Win and search \"ARAM\")",
    "勾上就创建一个叫“海克斯大乱斗助手”的快捷方式，取消就删掉它；卸载时也会一起删掉":
        "Tick to create an \"ARAM Mayhem Helper\" shortcut, untick to delete it; uninstalling deletes it too",
    "运行记录": "Log",
    "导出诊断文件": "Export diagnostics",
    "把状态、运行记录和最近一次海克斯截图存成一个文件（位置自己选，默认桌面），并打开所在文件夹，出问题时直接把文件发出去":
        "Save the status, log and the last augment screenshot to one file (you pick where, desktop by default) "
        "and open its folder, so you can send it when something goes wrong",
    "复制": "Copy",
    "只把文字版诊断信息复制到剪贴板": "Copy just the text diagnostics to the clipboard",
    "关掉程序，删掉程序文件和 Windows 记下的托盘图标、通知设置等记录；不动游戏文件，也不删导出的诊断文件":
        "Quit and delete the program files and what Windows remembers about it (tray icon, notification "
        "settings and so on); game files and exported diagnostics are not touched",
    "收到托盘": "Hide to tray",
    "v{current}（已从 v{previous} 更新）": "v{current} (updated from v{previous})",
    "改成这一个": "Point to this one",
    "已连接": "Connected",
    "ARAMKit 数据加载失败：{error}。{hint}": "Couldn't load ARAMKit data: {error}. {hint}",
    "（来自 {host}）": " (from {host})",
    "{data}；最近一次加载失败：{error}": "{data}; last load failed: {error}",
    "进入对局后自动识别": "Starts automatically in game",
    "{names}（按鼠标位置推测）": "{names} (guessed from the mouse)",
    "（第 {stage} 次选择）": " (pick {stage})",
    "已认出 {count} 张{stage}：{names}；还有 {missing} 张没认出": "Read {count} cards{stage}: {names}; {missing} not read",
    "已认出 {count} 张{stage}：{names}": "Read {count} cards{stage}: {names}",
    "等待海克斯选择界面": "Waiting for the augment pick screen",
    "系统：{system}，Python {python}": "System: {system}, Python {python}",
    "界面语言：{language}": "Language: {language}",
    "屏幕：{width}x{height}，缩放 {scale}%": "Screen: {width}x{height}, scale {scale}%",
    "数据地址：读取失败（{error}）": "Data hosts: couldn't read ({error})",
    "—— 运行记录 ——": "-- Log --",
    "已复制 ✓": "Copied ✓",
    "zip 压缩包 (*.zip)": "Zip archive (*.zip)",
    "文本文件 (*.txt)": "Text file (*.txt)",
    "保存诊断文件": "Save diagnostics",
    "（附件里的“{file}”是最近一次拿去识别的画面，涂黑的地方是本程序自己的小窗和评级）":
        "(The attached \"{file}\" is the last image used for recognition; "
        "the black areas are the helper's own windows and labels)",
    "导出诊断文件失败：%s": "Couldn't export diagnostics: %s",
    "导出失败": "Export failed",
    "诊断文件没能保存：{error}\n可以换个位置再试，或者先用“复制”把文字版复制出来。":
        "Couldn't save the diagnostics file: {error}\nTry another folder, or use \"Copy\" to copy the text.",
    "诊断文件已保存：%s": "Diagnostics saved: %s",
    "已导出 ✓": "Exported ✓",
    "打开文件夹失败：%s": "Couldn't open the folder: %s",

    # ---- ui/icons.py ----
    "图标下载失败（之后的不再记录）：%s（%s）": "Icon download failed (later failures are not logged): %s (%s)",

    # ---- ui/tier_window.py ----
    "输出": "Dmg dealt",
    "承伤": "Dmg taken",
    "急速": "Haste",
    "攻速": "Atk speed",
    "回能": "Energy",
    "治疗": "Healing",
    "护盾": "Shields",
    "数据没加载出来，稍后自动重试": "Data didn't load, will retry shortly",
    "技能改动 {keys}": "Changed {keys}",
    "有技能改动": "Ability changes",
    "{head}：{body}": "{head}: {body}",
    "胜率 {rate}": "Win {rate}",
    "选取 {rate}": "Pick {rate}",
    "仅 {count} 场": "only {count} games",
    "收起 ▴": "Show less ▴",
    "更多出装（共 {count} 套）▾": "More builds ({count}) ▾",
    "流派：{types}": "Style: {types}",
    "整个流派": "Whole style",
    "胜率": "Win",
    "选取率": "Pick",
    "收益率": "Lift",
    "展开全部 {count} 件 ▾": "Show all {count} ▾",
    "技能改动": "Changes",
    "召唤师技能": "Spells",
    "技能加点": "Skills",
    "出装加点": "Build",
    "出门装": "Starter",
    "{type} 第 {rank} 套": "{type} #{rank}",
    "核心出装": "Core",
    "鞋子": "Boots",
    "补充装备": "Later",
    "大乱斗调整": "Balance",
    "展开": "Open",
    "最小化：缩成一个小按钮，点一下就展开": "Minimize to a small button; click it to open again",
    "关掉小窗（下次选人、下局游戏还会出现；托盘菜单“显示小窗”可以马上找回）":
        "Close the small window (it comes back next champ select or game; tray menu \"Show small window\" "
        "brings it back now)",
    "正在启动…": "Starting…",
    "点一下展开小窗（按住可以拖动）": "Click to open the small window (drag to move)",
    "数据：ARAMKit {version}": "Data: ARAMKit {version}",
    "海克斯大乱斗 · {name}": "ARAM Mayhem · {name}",
    "{tier} 级 · ": "Tier {tier} · ",
    "{tier}胜率 {rate}": "{tier}Win rate {rate}",
    "海克斯大乱斗 · 英雄强度": "ARAM Mayhem · Champion tiers",

    # ---- ui/updater.py ----
    "正在获取校验值…": "Getting the checksum…",
    "正在检查新版本能不能正常打开（十几秒）…": "Checking that the new version starts (10-20 s)…",
    "（{date} 发布）": " (released {date})",
    "发现新版本 <b>v{version}</b>{date}，你现在用的是 v{current}。":
        "New version <b>v{version}</b>{date} is available. You have v{current}.",
    "已经是最新版本 v{version}{date}。<br>按住了 Shift：可以重新下载安装这个版本（程序文件坏了时修复用）。":
        "You already have the latest version v{version}{date}.<br>"
        "Shift was held: you can download and install it again (to repair broken program files).",
    "这里看不到发布说明，点“打开下载页”查看。": "Release notes aren't available here. Click \"Open download page\".",
    "立即更新": "Update now",
    "重新安装": "Reinstall",
    "下载新版本，核对校验值、试运行通过后替换程序文件，几秒后自动重新打开；不需要管理员权限，快捷方式不用重建":
        "Downloads the new version, checks its checksum and test-runs it, then replaces the program files "
        "and reopens in a few seconds. No admin rights needed; shortcuts keep working",
    "打开下载页": "Open download page",
    "以后再说": "Not now",
    "正在取消…": "Cancelling…",
    "正在准备…": "Preparing…",
    "正在下载 {done}": "Downloading {done}",
    "（{speed} MB/秒）": " ({speed} MB/s)",
    "正在解压…": "Extracting…",
    "✓ 准备好了（{checked}）。助手马上关闭，几秒后自动打开 v{version}。":
        "✓ Ready ({checked}). The helper closes now and v{version} opens in a few seconds.",
    "重试": "Retry",
    "已取消，下载的文件已经删掉。": "Cancelled. The downloaded files were deleted.",
    "更新没成功：{error}\n原来的程序没有动，可以照常使用。":
        "Update failed: {error}\nThe current version wasn't touched and still works.",
    "正在检查…": "Checking…",
    "正在问 GitHub 最新版本": "Asking GitHub for the latest version",
    "有新版本 v{version}": "New version v{version}",
    "点一下查看新版本，可以直接更新": "Click to see the new version and update",
    "检查更新失败：%s": "Update check failed: %s",
    "检查更新失败：{error}\n\n可以过一会儿再试，或者打开下载页看看。":
        "Update check failed: {error}\n\nTry again later, or open the download page.",
    "发现新版本 v%s（现在是 v%s）": "New version v%s available (you have v%s)",
    "已经是最新版本（GitHub 上最新是 v%s，现在是 v%s）": "Already up to date (latest on GitHub is v%s, you have v%s)",
    "已经是最新版本 v{version}。": "You already have the latest version v{version}.",
    "现在是从源码运行的，不能自动更新：用 git pull 更新源码，或者到下载页下载打包好的程序。":
        "Running from source, so it can't update itself: use git pull, or download the packaged program.",
    "只有 Windows 版能自动更新。": "Only the Windows version can update itself.",
    "这个版本没有 Windows 压缩包，请到下载页看看。": "This release has no Windows zip. Please check the download page.",
    "开始更新到 v%s": "Updating to v%s",
    "已取消": "Cancelled",
    "取消了更新": "Update cancelled",
    "更新没成功：%s": "Update failed: %s",
    "新版本 v%s 已经准备好（%s），助手退出，由更新脚本换文件":
        "New version v%s is ready (%s); quitting so the update script can replace the files",
    "启动更新脚本失败：%s": "Couldn't start the update script: %s",
    "没能启动更新：{error}": "Couldn't start the update: {error}",

    # ---- update.py ----
    "看不懂最新版本的版本号：{tag}": "Can't understand the latest version number: {tag}",
    "GitHub 返回的内容看不懂": "Can't understand GitHub's response",
    "GitHub 限制了查询次数（同一网络一小时 60 次），过一会儿再试":
        "GitHub rate limit reached (60 checks an hour per network); try again later",
    "还没有发布过任何版本": "No release has been published yet",
    "GitHub 返回的不是 JSON（可能被网络拦截了）": "GitHub didn't return JSON (maybe blocked by the network)",
    "没找到最新版本（HTTP {status}）": "Latest version not found (HTTP {status})",
    "没查到最新版本（{errors}）": "Couldn't get the latest version ({errors})",
    "发布附带的校验文件格式不对，为了安全不安装": "The release's checksum file looks wrong; not installing, to be safe",
    "下载校验文件失败：{reason}": "Couldn't download the checksum file: {reason}",
    "这个版本没有附带校验值，为了安全不自动安装，请到下载页手动下载":
        "This release has no checksum, so it won't be installed automatically; please download it manually",
    "GitHub 给的校验值和发布附带的校验文件对不上，为了安全不安装":
        "GitHub's checksum doesn't match the release's checksum file; not installing, to be safe",
    "下载失败：{reason}": "Download failed: {reason}",
    "下载的文件大小不对（{done} 字节，应该是 {size}），可能没下载完，再试一次":
        "The download has the wrong size ({done} bytes, expected {size}); it may be incomplete, try again",
    "下载的文件和 GitHub 给的校验值对不上（可能下载出错，或者被改过），已经删掉，没有安装":
        "The download doesn't match GitHub's checksum (download error or tampering); deleted, not installed",
    "压缩包打不开：{error}": "Can't open the zip: {error}",
    "压缩包里有不安全的路径，不安装：{path}": "The zip contains an unsafe path; not installing: {path}",
    "压缩包的结构不对（{path}），不像是这个程序的发布包":
        "The zip has an unexpected layout ({path}); it doesn't look like a release of this program",
    "压缩包里没有 {exe} 和 _internal，不像是这个程序的发布包":
        "The zip has no {exe} and _internal; it doesn't look like a release of this program",
    "程序文件夹的路径太长了，解压时会超过 Windows 的路径长度限制：{folder}\n"
    "把整个文件夹挪到短一点的位置（比如 D:\\Apps\\海克斯助手）再更新":
        "The program folder path is too long; extracting would exceed the Windows path limit: {folder}\n"
        "Move the whole folder somewhere shorter (for example D:\\Apps\\ARAM) and update again",
    "新版本打不开（{error}），可能被杀毒软件拦了，没有安装":
        "The new version won't start ({error}); antivirus may have blocked it. Not installed",
    "新版本自检 {minutes} 分钟还没结束，没有安装": "The new version's self-test didn't finish in {minutes} min; not installed",
    "新版本在这台电脑上自检没通过（退出码 {code}），没有安装。":
        "The new version failed its self-test on this PC (exit code {code}); not installed.",
    "查不了新版本 exe 的数字签名（{error}），为了安全不安装":
        "Can't check the new exe's digital signature ({error}); not installing, to be safe",
    "现在这一版有数字签名，新版本的 exe 却没有有效签名（{status}），为了安全不安装":
        "This version is signed but the new exe has no valid signature ({status}); not installing, to be safe",
    "新版本 exe 的签名者和现在这一版不一样，为了安全不安装":
        "The new exe is signed by someone else than this version; not installing, to be safe",
    "数字签名有效（{signer}）": "valid digital signature ({signer})",
    "程序文件夹不能写入（{error}）：{folder}\n可能放在了需要管理员权限的位置（比如 Program Files）。"
    "把整个文件夹挪到别处（比如 D:\\Apps）再更新，或者到下载页手动下载新版本。":
        "Can't write to the program folder ({error}): {folder}\n"
        "It may be in a place that needs admin rights (such as Program Files). Move the whole folder elsewhere "
        "(for example D:\\Apps) and update again, or download the new version manually.",
    "这个版本没有 Windows 压缩包，请到下载页看看": "This release has no Windows zip; please check the download page",
    "磁盘空间不够：更新要大约 {needed} MB，{drive} 现在只剩 {free} MB":
        "Not enough disk space: the update needs about {needed} MB, {drive} has only {free} MB free",
    "SHA256 校验通过（{sha}…）": "SHA256 checked ({sha}…)",
    "新版本自检通过": "new version passed its self-test",
    "更新文件没能写入：{error}": "Couldn't write the update files: {error}",

    # ---- vision/ocr.py ----
    "没有安装 rapidocr_onnxruntime": "rapidocr_onnxruntime is not installed",
    "没有安装 winrt 相关包（pip install .[winrt]）": "The winrt packages are not installed (pip install .[winrt])",
    "Windows 没有中文 OCR 语言包：设置 → 时间和语言 → 语言 → 添加中文（简体）":
        "Windows has no Chinese OCR language pack: Settings -> Time & language -> Language -> add Chinese (Simplified)",
    "OCR 引擎：%s": "OCR engine: %s",

    # ---- vision/screen.py ----
    "GDI 截图不可用，改用 mss：%s": "GDI capture unavailable, using mss: %s",
    "GetDC 失败": "GetDC failed",
    "CreateCompatibleDC 失败": "CreateCompatibleDC failed",
    "CreateDIBSection 失败": "CreateDIBSection failed",
    "截图区域是空的：{rect}": "The capture area is empty: {rect}",
    "截图器已经关闭": "The screen grabber is closed",
    "BitBlt 失败": "BitBlt failed",
}
