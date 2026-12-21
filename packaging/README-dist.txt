海克斯大乱斗助手 使用说明
==========================
English: see "ARAM Mayhem Helper - Read me" further down in this file.

【打开】
双击 AramHexHelper.exe。不用安装，也不需要管理员权限。支持 64 位 Windows 10 / 11。
第一次打开时如果 Windows 提示“Windows 已保护你的电脑”：点“更多信息”→“仍要运行”。
这是 Windows 对没有数字签名、或者下载的人还不多的新程序的提示，不是病毒。杀毒软件拦截时选“允许”，或者把这个文件夹加入信任。
不要把 exe 单独拿出来（也不要把它拖到桌面）：它要和旁边的 _internal 文件夹放在一起才能运行。
同一个文件夹里的 TftHelper.exe 是一起打包的云顶之弈助手，见下面【云顶之弈助手（原型）】。

【以后不用再打开这个文件夹】
双击这个文件夹里的“创建快捷方式.bat”，桌面和开始菜单里会各多一个“海克斯大乱斗助手”（英文界面叫“ARAM Mayhem Helper”），以后双击它就能打开。
也可以在主窗口的“快捷方式”一栏勾选（第一次打开时主窗口顶上也会提示）。
开始菜单里的可以按 Win 键搜“海克斯”找到。想固定到任务栏：打开助手后右键任务栏上的图标，选“固定到任务栏”。
换了新版本的文件夹，在新版本里再建一次，快捷方式就会改成打开新版本。

【语言 / Language】
主窗口右上角可以选“中文”或“English”（托盘菜单“语言 / Language”也行），换了会自动重启助手。
第一次打开时按 Windows 的显示语言：中文 Windows 用中文，其他用英文。英文界面里英雄、海克斯、装备的名称也是英文的。
选的语言记在注册表里一个值（HKCU\Software\AramHexHelper 的 Language），只在你换语言时写，卸载时一起删掉。

【游戏设置】
游戏里把显示模式改成“无边框”（全屏窗口化），海克斯评级才能显示在游戏上面。
需要联网：数据每次启动时从 ARAMKit 读取，只放在内存里。
aramkit.cn（中文站）和 aramkit.com（英文站）能打开其中一个就能用，程序会自动换着试。
两个都打不开时，主窗口“数据”一行会写明原因，每 30 秒自动重试，网络好了不用重启。

【怎么用】
· 主窗口显示连接状态。最小化或点关闭会收进右下角托盘，程序继续运行；单击托盘图标重新打开，右键可以退出。
· 选人时自动弹出英雄强度小窗；对局中换成出装和加点。
· 海克斯三选一时，每张卡上方显示你这个英雄拿这张卡的评级和胜率。
· 小窗挡视线时点 – 缩成小按钮，点 × 这一局不再显示；托盘菜单“显示小窗”可以找回来。

【更新】
点主窗口标题旁边的“检查更新”（或者右键托盘图标 →“检查更新…”）。有新版本时点“立即更新”：
程序会下载新版本、核对校验值、先试运行一遍，都没问题才关掉自己、换成新文件，几秒后新版本自动打开。
不需要管理员权限，快捷方式不用重建；中间出问题会恢复成原来的版本。只在你点的时候联网问 GitHub。
下载不动时点“打开下载页”，用浏览器下载 zip，解压到新的文件夹。

【云顶之弈助手（原型）】
TftHelper.exe 是云顶之弈（TFT）助手：一个盖在游戏上面的置顶小窗，数据来自 MetaTFT（https://www.metatft.com）。
双击 TftHelper.exe 打开，或者右键大乱斗助手的托盘图标 →“打开云顶之弈助手”。它是单独的程序，大乱斗助手不用开着；
已经开着时再打开一次，会把它的小窗叫出来。
五页：阵容（MetaTFT 的阵容榜，可以换段位、搜英雄或羁绊）、阵容详情（出装、装备优先级、优先给谁带装备、
每个等级的阵容和站位、复制阵容代码）、装备（点手里的散件，看能合什么、适合哪些阵容）、海克斯（强度榜）、
目标（设了目标阵容后局内要看的要点）。英雄和装备都用小图标显示，鼠标停上去看名字和说明。
拖空白处移动小窗，右下角拖动改大小；– 缩成小按钮，↻ 重新下载数据，× 退出。游戏里同样要用“无边框”。
这是原型，只有中文界面。和大乱斗助手不同，它会在 %LOCALAPPDATA%\tft-helper 里存两样东西：
选的段位（settings.json）和英雄头像、装备图标的缓存（icons 文件夹），卸载时一起删掉。

【出问题时】
主窗口点“导出诊断文件”，把生成的文件发给给你这个程序的人。

【卸载】
双击这个文件夹里的“卸载.bat”（或者右键托盘图标 →“卸载…”）。
它会关掉程序（大乱斗助手和云顶之弈助手）、删掉这个文件夹里的程序文件和桌面、开始菜单里的快捷方式，
并清理 Windows 记下的托盘图标、通知设置等记录（只限本程序），以及云顶之弈助手存的段位和图标缓存。
不会动英雄联盟的任何文件；你导出的诊断文件不会删。下载的 zip 压缩包可以自己删掉。

【安全】
只读游戏客户端的本地接口，加上截屏识别海克斯文字；不改游戏文件、不读写游戏内存、不模拟按键。
程序运行时不往硬盘写文件（只有你点了“创建快捷方式”才会建快捷方式，点了“立即更新”才会下载新版本，换了语言才会在注册表里记下选的语言），也不会自己加开机启动。
云顶之弈助手不截屏、不读游戏客户端，只是一个独立的置顶小窗；它存的两样东西见上面【云顶之弈助手（原型）】。
本工具不是 Riot Games、腾讯或 ARAMKit 的官方产品。

项目主页：https://github.com/HHCreator/aram-hextech-helper


------------------------------------------------------------

ARAM Mayhem Helper - Read me
============================

[Open]
Double-click AramHexHelper.exe. No installation and no administrator rights needed. Works on 64-bit Windows 10 / 11.
If Windows says "Windows protected your PC" the first time: click "More info", then "Run anyway".
Windows shows this for new programs that are not signed or not yet downloaded by many people; it is not a virus.
If your antivirus blocks it, choose "Allow", or add this folder to its trusted list.
Don't take the exe out on its own (or drag it to the desktop): it only runs next to the _internal folder.

The file names in this folder are Chinese:
  创建快捷方式.bat = Create shortcuts
  卸载.bat = Uninstall
  使用说明.txt = this read me
TftHelper.exe in the same folder is the TFT Helper that comes with it, see [TFT Helper (prototype)] below.

[Language]
Pick "中文" or "English" in the top-right corner of the main window (or in the tray menu "语言 / Language").
The helper restarts in the new language.
The first time, it follows the Windows display language: Chinese on Chinese Windows, English otherwise.
In English, champion, augment and item names are English too.
Your choice is kept in one registry value (HKCU\Software\AramHexHelper, Language). It is written only when you
switch languages and removed when you uninstall.

[Skip this folder next time]
Double-click "创建快捷方式.bat" (Create shortcuts) in this folder: you get an "ARAM Mayhem Helper" shortcut on the
desktop and in the Start menu. You can also tick the boxes in the "Shortcuts" row of the main window (the main
window also suggests it the first time).
In the Start menu, press the Win key and type "ARAM". To pin it to the taskbar: open the helper, right-click its
taskbar icon and choose "Pin to taskbar".
After moving to a new version folder, create the shortcuts again from the new version so they open the new one.

[Game settings]
Set the in-game window mode to "Borderless" so the augment ratings can show on top of the game.
Needs internet: the data is read from ARAMKit each time the helper starts and kept in memory only.
It works as long as either aramkit.com (English site) or aramkit.cn (Chinese site) can be reached; the helper tries both.
If neither can be reached, the "Data" row of the main window says why, and the helper retries every 30 seconds,
no restart needed.

[How to use]
- The main window shows the connection status. Minimizing or closing it sends it to the tray (bottom right) and the
  helper keeps running. Click the tray icon to open it again; right-click it to quit.
- In champ select, a small window with champion tiers pops up; in game it shows the build and skill order.
- On the augment pick screen, each card shows the rating and win rate of that augment for your champion.
- If a small window is in the way, click - to shrink it to a small button, or x to hide it for this game.
  Tray menu "Show small window" brings it back.

[Updates]
Click "Check for updates" next to the main window title (or right-click the tray icon, "Check for updates...").
When there is a new version, click "Update now": the helper downloads it, checks its checksum and test-runs it.
Only if all of that is fine does it close itself and swap in the new files; the new version opens a few seconds later.
No administrator rights needed and the shortcuts keep working; if something goes wrong, the old version is restored.
GitHub is only contacted when you click.
If the download does not work, click "Open download page", download the zip in your browser and unzip it into a
new folder.

[TFT Helper (prototype)]
TftHelper.exe is a Teamfight Tactics helper: an always-on-top overlay with team comps from MetaTFT
(https://www.metatft.com). Its interface is Chinese only for now.
Double-click TftHelper.exe, or right-click the ARAM helper's tray icon and choose "Open TFT Helper". It is a
separate program, so the ARAM helper does not need to be running; opening it again brings its window back.
Unlike the ARAM helper, it saves two things in %LOCALAPPDATA%\tft-helper: the rank filter you picked
(settings.json) and a cache of champion and item pictures (icons folder). The uninstaller removes them.

[If something goes wrong]
Click "Export diagnostics" in the main window and send the file to whoever gave you this program.

[Uninstall]
Double-click "卸载.bat" (Uninstall) in this folder (or right-click the tray icon, "Uninstall...").
It closes the helper (and the TFT Helper), deletes the program files in this folder and the desktop / Start menu
shortcuts, and cleans up the tray icon, notification and other records Windows keeps (for this program only), plus
the TFT Helper's rank choice and picture cache.
No game files are touched, and diagnostic files you exported are kept. You can delete the downloaded zip yourself.

[Safety]
The helper only reads the game client's local interfaces, plus screenshots to read the augment names. It does not
change game files, read or write game memory, or simulate key presses.
While running it writes no files to disk (shortcuts only when you click "Create shortcuts", a new version only when
you click "Update now", and the language value above only when you switch languages), and it never adds itself to
startup. The TFT Helper takes no screenshots and does not read the game client; what it saves is listed above.
This tool is not an official product of Riot Games, Tencent or ARAMKit.

Project page: https://github.com/HHCreator/aram-hextech-helper
