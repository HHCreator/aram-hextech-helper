<#
海克斯大乱斗助手 卸载脚本

只清理当前用户下属于本程序的东西，不需要管理员权限，不碰英雄联盟的任何文件：
  1. 关掉从这个文件夹运行的助手（包括一起打包的云顶之弈助手 TftHelper.exe）；
  2. 删除程序文件（AramHexHelper.exe、TftHelper.exe、_internal 文件夹、创建快捷方式.bat、卸载.bat、使用说明.txt，
     以及在线更新没弄完时留下的 _update 文件夹），文件夹空了再把文件夹删掉；文件夹里不认识的文件一律不删；
  3. 清理 Windows 自动记下的、只和本程序有关的记录：托盘图标设置、通知设置、程序名称缓存、
     兼容性记录、使用记录，以及指向已删除程序的快捷方式（包括程序里创建的桌面、开始菜单快捷方式）和开机启动项；
  4. 删掉云顶之弈助手记下的设置和头像、装备图标缓存（%LOCALAPPDATA%\tft-helper 里的 settings.json 和 icons，
     文件夹空了再把文件夹删掉）。
你导出的诊断文件不会删除（它们在你自己选的位置）。
AramHexHelper.exe 这个名字只有本程序用，Windows 记录里任何位置的它都算本程序的；TftHelper.exe 这个名字
别的程序也可能用，只清理这个文件夹里那一份的记录。

一般不用手动运行：双击程序文件夹里的“卸载.bat”，或在主窗口 / 托盘菜单里点“卸载…”。
手动运行：
  powershell -NoProfile -ExecutionPolicy Bypass -File uninstall.ps1 -AppDir <程序文件夹>

界面语言（中文 / English）和程序里的顺序一样：-Lang（从程序里卸载时传进来）> 环境变量 ARAM_HELPER_LANG
> 用户在程序里选过的语言（HKCU\Software\AramHexHelper 的 Language，卸载时会删掉，所以一开始就读）> Windows 显示语言。

退出码：0 卸载完成；1 用户取消；2 这个文件夹不是本程序；3 卸载了，但有东西没删掉。
这个文件必须保存成带 BOM 的 UTF-8，Windows PowerShell 5.1 才能读对里面的中文。
中文引号“”只能写在单引号字符串或注释里：PowerShell 把它们当成英文双引号，写在双引号字符串里会把字符串提前截断。
#>
param(
    [Parameter(Mandatory = $true)][string]$AppDir,
    [int]$WaitPid = 0,          # 从程序里卸载时：先等这个进程（程序自己）退出
    [switch]$Yes,               # 不再问“确定吗”（程序里已经问过）
    [switch]$Silent,            # 不弹任何窗口，结果打印出来（自动测试用）
    [switch]$CleanupScript,     # 结束时删掉脚本自己（程序会先把脚本复制到临时文件夹再运行）
    [string]$Lang = ''          # 界面语言 zh-CN / en-US；不给时按上面说的顺序找
)

$ErrorActionPreference = 'Stop'

function Get-UiLanguage {
    $saved = $null
    try {
        $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Software\AramHexHelper')
        if ($key) {
            $saved = [string]$key.GetValue('Language', '')
            $key.Close()
        }
    } catch { }
    foreach ($value in $Lang, $env:ARAM_HELPER_LANG, $saved) {
        if ($value -like 'zh*') { return 'zh-CN' }
        if ($value -like 'en*') { return 'en-US' }
    }
    if ([System.Globalization.CultureInfo]::CurrentUICulture.Name -like 'zh*') { return 'zh-CN' }
    return 'en-US'
}
$English = (Get-UiLanguage) -eq 'en-US'
# 按界面语言选一句：Tr '中文' 'English'
function Tr([string]$Zh, [string]$En) {
    if ($English) { return $En }
    return $Zh
}

$ExeName = 'AramHexHelper.exe'
$ProcessName = 'AramHexHelper'
# 一起打包的云顶之弈助手（和大乱斗助手共用 _internal）
$TftExeName = 'TftHelper.exe'
$TftProcessName = 'TftHelper'
$AppTitle = Tr '海克斯大乱斗助手' 'ARAM Mayhem Helper'
$BoxTitle = Tr "$AppTitle - 卸载" "$AppTitle - Uninstall"
# 程序文件夹里属于本程序的东西（打包时生成，见 packaging/AramHexHelper.spec；英文界面也是这几个中文文件名）
$OwnFiles = @($ExeName, $TftExeName, '创建快捷方式.bat', '卸载.bat', '使用说明.txt')
# 万一以后的版本用 Qt 存过设置或缓存，会放在这些名字下面；现在的版本只在 AramHexHelper 下面记界面语言
$OwnNames = @('海克斯大乱斗助手', 'AramHexHelper', 'aram-hextech-helper')

$Removed = New-Object System.Collections.Generic.List[string]
$Cleaned = New-Object System.Collections.Generic.List[string]
$Problems = New-Object System.Collections.Generic.List[string]

function Show-Box([string]$Text, [string]$Buttons = 'OK', [string]$Icon = 'Information') {
    if ($Silent) {
        Write-Host $Text
        return 'Yes'
    }
    Add-Type -AssemblyName System.Windows.Forms
    $owner = New-Object System.Windows.Forms.Form
    $owner.TopMost = $true   # 没有控制台窗口时，对话框也要显示在最前面
    try {
        return [string][System.Windows.Forms.MessageBox]::Show($owner, $Text, $BoxTitle, $Buttons, $Icon)
    } finally {
        $owner.Dispose()
    }
}

# Windows 的有些记录（运行次数、托盘图标）把常用文件夹写成 {GUID}\...（比如“下载”文件夹，GUID 是
# Windows 固定的 KNOWNFOLDERID），换回真实路径再比较。别的 GUID 不认识，原样返回
function Resolve-KnownFolder([string]$Path) {
    if (-not ($Path -match '^(\{[0-9A-Fa-f-]{36}\})(.*)$')) { return $Path }
    $guid = $Matches[1]
    $rest = $Matches[2]
    if ($null -eq $script:KnownFolders) {
        $downloads = $null
        try { $downloads = [string](New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path } catch { }
        if (-not $downloads -and $env:USERPROFILE) { $downloads = Join-Path $env:USERPROFILE 'Downloads' }
        $script:KnownFolders = @{   # 键不分大小写
            '{374DE290-123F-4565-9164-39C4925E467B}' = $downloads
            '{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}' = [Environment]::GetFolderPath('Desktop')
            '{FDD39AD0-238F-46AF-ADB4-6C85480369C7}' = [Environment]::GetFolderPath('MyDocuments')
            '{5E6C858F-0E22-4760-9AFE-EA3317B67173}' = [Environment]::GetFolderPath('UserProfile')
            '{F1B32785-6FBA-4FCF-9D55-7B8E7F157091}' = [Environment]::GetFolderPath('LocalApplicationData')
            '{3EB685DB-65F9-4CF6-A03A-E3EF65729F3D}' = [Environment]::GetFolderPath('ApplicationData')
            '{905E63B6-C1BF-494E-B29C-65B732D3D21A}' = [Environment]::GetFolderPath('ProgramFiles')
            '{6D809377-6AF0-444B-8957-A3773F02200E}' = [Environment]::GetFolderPath('ProgramFiles')
            '{7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E}' = [Environment]::GetFolderPath('ProgramFilesX86')
        }
    }
    $base = [string]$script:KnownFolders[$guid]
    if (-not $base) { return $Path }
    return $base.TrimEnd('\') + $rest
}

# 这条记录（路径、命令行）是不是本程序的：任何位置的 AramHexHelper.exe，或者这个文件夹里的 TftHelper.exe
function Test-OurExe([string]$Text) {
    if (-not $Text) { return $false }
    if ($Text -like "*$ExeName*") { return $true }
    if ($Text -notlike "*\$TftExeName*") { return $false }
    return (Resolve-KnownFolder $Text).StartsWith($AppPrefix + $TftExeName, [System.StringComparison]::OrdinalIgnoreCase)
}

# ---- 0. 确认是本程序的文件夹 ------------------------------------------------

try {
    $AppDir = [System.IO.Path]::GetFullPath($AppDir.Trim().Trim('"'))
} catch {
    Show-Box (Tr "文件夹路径不对，没有删除任何东西：`n$AppDir" "The folder path is not valid. Nothing was deleted:`n$AppDir") 'OK' 'Warning' | Out-Null
    exit 2
}
if ($AppDir.Length -gt 3) { $AppDir = $AppDir.TrimEnd('\') }

$ExePath = Join-Path $AppDir $ExeName
$TftExePath = Join-Path $AppDir $TftExeName
$AppPrefix = $AppDir.TrimEnd('\') + '\'
$Internal = Join-Path $AppDir '_internal'
$HasExe = Test-Path -LiteralPath $ExePath -PathType Leaf
$HasInternal = Test-Path -LiteralPath (Join-Path $Internal 'aram_helper') -PathType Container
if (-not $HasExe -and -not $HasInternal) {
    Show-Box (Tr "这个文件夹里没有找到$($AppTitle)，没有删除任何东西：`n$AppDir" "$AppTitle was not found in this folder. Nothing was deleted:`n$AppDir") 'OK' 'Warning' | Out-Null
    exit 2
}

# 文件夹被删掉之前，先离开它（当前目录在里面时删不掉）
try { [System.IO.Directory]::SetCurrentDirectory([System.IO.Path]::GetTempPath()) } catch { }
try { Set-Location -LiteralPath ([System.IO.Path]::GetTempPath()) } catch { }

if (-not $Yes -and -not $Silent) {
    if ($English) {
        $question = "Uninstall $($AppTitle)?`n`n" +
            "· Close the running helper`n" +
            "· Delete the program files: $AppDir`n" +
            "· Clean up the tray icon, notification and other records Windows keeps (for this program only)`n`n" +
            "No game files are touched, and diagnostic files you exported are kept."
    } else {
        $question = "要卸载$($AppTitle)吗？`n`n" +
            "· 关闭正在运行的助手`n" +
            "· 删除程序文件：$AppDir`n" +
            "· 清理 Windows 记下的托盘图标、通知设置等记录（只限本程序）`n`n" +
            "不会动英雄联盟的任何文件；你导出的诊断文件也不会删。"
    }
    if ((Show-Box $question 'YesNo' 'Question') -ne 'Yes') { exit 1 }
}

# ---- 1. 关掉正在运行的助手 --------------------------------------------------

if ($WaitPid -gt 0) {
    # 从程序里点的“卸载”：程序会自己退出，等它一会儿
    try { Wait-Process -Id $WaitPid -Timeout 20 -ErrorAction Stop } catch { }
}

# 从这个文件夹打开的大乱斗助手和云顶之弈助手
function Get-OurProcesses {
    @(Get-Process -Name $ProcessName, $TftProcessName -ErrorAction SilentlyContinue | Where-Object {
        $path = $null
        try { $path = [System.IO.Path]::GetFullPath($_.Path) } catch { }
        $path -and (($path -ieq $ExePath) -or ($path -ieq $TftExePath))
    })
}

foreach ($proc in (Get-OurProcesses)) {
    try {
        Stop-Process -Id $proc.Id -Force -ErrorAction Stop
        [void]$proc.WaitForExit(5000)
    } catch {
        $Problems.Add((Tr "没能关掉正在运行的助手（进程 $($proc.Id)）：$($_.Exception.Message)" "Could not close the running helper (process $($proc.Id)): $($_.Exception.Message)"))
    }
}

# ---- 2. 删除程序文件 --------------------------------------------------------

function Remove-WithRetry([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    $message = ''
    for ($i = 0; $i -lt 20; $i++) {
        try {
            Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop
        } catch {
            $message = $_.Exception.Message
        }
        if (-not (Test-Path -LiteralPath $Path)) {
            $Removed.Add($Path)
            return
        }
        Start-Sleep -Milliseconds 500   # 程序刚退出时文件可能还被占用一小会儿
    }
    $Problems.Add((Tr "删不掉：$Path（$message）" "Could not delete: $Path ($message)"))
}

function Get-ProtectedFolders {
    $list = New-Object System.Collections.Generic.List[string]
    foreach ($name in 'UserProfile', 'Desktop', 'DesktopDirectory', 'MyDocuments', 'ApplicationData',
                      'LocalApplicationData', 'ProgramFiles', 'ProgramFilesX86', 'Windows', 'StartMenu',
                      'Programs', 'Startup', 'CommonDesktopDirectory') {
        try { $list.Add([Environment]::GetFolderPath($name)) } catch { }
    }
    try { $list.Add((New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path) } catch { }
    $list.Add((Join-Path $env:USERPROFILE 'Downloads'))
    $list.Add([System.IO.Path]::GetTempPath())
    @($list | Where-Object { $_ } | ForEach-Object { $_.TrimEnd('\') })
}

function Remove-IfEmpty([string]$Path) {
    if (-not $Path -or -not (Test-Path -LiteralPath $Path -PathType Container)) { return $false }
    $full = $Path.TrimEnd('\')
    if ($full -match '^[A-Za-z]:$') { return $false }                         # 整个磁盘
    if ((Get-ProtectedFolders) -contains $full) { return $false }             # 桌面、下载等
    if (@(Get-ChildItem -LiteralPath $Path -Force -ErrorAction SilentlyContinue).Count -gt 0) { return $false }
    try {
        Remove-Item -LiteralPath $Path -Force -ErrorAction Stop
        $Removed.Add($Path)
        return $true
    } catch {
        return $false
    }
}

Remove-WithRetry $ExePath
Remove-WithRetry $TftExePath
if ($HasInternal) {
    # _internal 是 PyInstaller 打包程序的公用名字。同一个文件夹里还有别的程序时，可能是它的，不删
    $otherExe = @(Get-ChildItem -LiteralPath $AppDir -Filter '*.exe' -File -Force -ErrorAction SilentlyContinue |
        Where-Object { $OwnFiles -notcontains $_.Name })
    if ($otherExe.Count -gt 0) {
        $Problems.Add((Tr "文件夹里还有别的程序（$($otherExe[0].Name)），为了不弄坏它，没有删 _internal 文件夹：$Internal" "Another program is in the folder ($($otherExe[0].Name)), so the _internal folder was kept to avoid breaking it: $Internal"))
    } else {
        Remove-WithRetry $Internal
    }
}
foreach ($name in $OwnFiles) {
    if ($name -notlike '*.exe') { Remove-WithRetry (Join-Path $AppDir $name) }
}
# 在线更新用的文件夹（下载的新版本、换下来的旧版本），更新完会自己删掉；没弄完时可能还在
Remove-WithRetry (Join-Path $AppDir '_update')

$LeftInFolder = @()
if (Remove-IfEmpty $AppDir) {
    # 用 Windows 自带的“全部解压缩”时，外面还会多一层以压缩包命名的文件夹
    $parent = Split-Path -Parent $AppDir
    if ($parent -and (Split-Path -Leaf $parent) -like 'AramHexHelper*') { [void](Remove-IfEmpty $parent) }
} elseif (Test-Path -LiteralPath $AppDir) {
    $LeftInFolder = @(Get-ChildItem -LiteralPath $AppDir -Force -ErrorAction SilentlyContinue |
        Select-Object -First 5 -ExpandProperty Name)
}

# ---- 3. 清理 Windows 记下的、只和本程序有关的记录（只动当前用户） --------------

$HKCU = [Microsoft.Win32.Registry]::CurrentUser

# 删掉某个注册表项下面符合条件的值。$Match 收到 (值名, 打开的项)。
function Remove-RegValues([string]$SubKey, [scriptblock]$Match, [string]$Label) {
    $key = $null
    try {
        $key = $HKCU.OpenSubKey($SubKey, $true)
        if ($null -eq $key) { return }
        foreach ($name in $key.GetValueNames()) {
            if (-not (& $Match $name $key)) { continue }
            try {
                $key.DeleteValue($name, $false)
                $Cleaned.Add($Label)
            } catch {
                $Problems.Add((Tr "没能清理$Label：$name（$($_.Exception.Message)）" "Could not clean up $($Label): $name ($($_.Exception.Message))"))
            }
        }
    } catch {
        # 这一项读不了（不存在、没权限），跳过
    } finally {
        if ($key) { $key.Close() }
    }
}

# 删掉某个注册表项下面符合条件的子项（整棵）。$Match 收到 (子项名, 打开的子项)。$Depth > 1 时往下找几层。
function Remove-RegSubKeys([string]$SubKey, [scriptblock]$Match, [string]$Label, [int]$Depth = 1) {
    $key = $null
    try {
        $key = $HKCU.OpenSubKey($SubKey, $true)
        if ($null -eq $key) { return }
        foreach ($child in $key.GetSubKeyNames()) {
            $hit = $false
            $childKey = $null
            try {
                $childKey = $key.OpenSubKey($child)
                $hit = [bool](& $Match $child $childKey)
            } catch {
            } finally {
                if ($childKey) { $childKey.Close() }
            }
            if ($hit) {
                try {
                    $key.DeleteSubKeyTree($child, $false)
                    $Cleaned.Add($Label)
                } catch {
                    $Problems.Add((Tr "没能清理$Label：$child（$($_.Exception.Message)）" "Could not clean up $($Label): $child ($($_.Exception.Message))"))
                }
            } elseif ($Depth -gt 1) {
                Remove-RegSubKeys "$SubKey\$child" $Match $Label ($Depth - 1)
            }
        }
    } catch {
    } finally {
        if ($key) { $key.Close() }
    }
}

function ConvertFrom-Rot13([string]$Text) {
    $chars = $Text.ToCharArray()
    for ($i = 0; $i -lt $chars.Length; $i++) {
        $c = [int]$chars[$i]
        if ($c -ge 65 -and $c -le 90) { $chars[$i] = [char](65 + ($c - 65 + 13) % 26) }
        elseif ($c -ge 97 -and $c -le 122) { $chars[$i] = [char](97 + ($c - 97 + 13) % 26) }
    }
    return -join $chars
}

# 从命令行里取出 exe 路径："C:\...\AramHexHelper.exe" --参数（TftHelper.exe 也一样）
function Get-ExeFromCommand([string]$Command) {
    if ($Command -match '(?i)"?([^"]*?(?:AramHexHelper|TftHelper)\.exe)') { return $Matches[1].Trim() }
    return $null
}

$NameMatch = { param($name, $key) Test-OurExe $name }

# 托盘图标设置（Windows 11：设置 → 个性化 → 任务栏 → 其他系统托盘图标）
Remove-RegSubKeys 'Control Panel\NotifyIconSettings' {
    param($name, $key)
    $key -and (Test-OurExe ([string]$key.GetValue('ExecutablePath', '')))
} (Tr '托盘图标设置' 'tray icon settings')

# 通知设置（设置 → 系统 → 通知 里的应用列表）
$notifyLabel = Tr '通知设置' 'notification settings'
Remove-RegSubKeys 'Software\Microsoft\Windows\CurrentVersion\Notifications\Settings' { param($name, $key) $name -like '*AramHexHelper*' } $notifyLabel 4
Remove-RegSubKeys 'Software\Microsoft\Windows\CurrentVersion\PushNotifications\Backup' { param($name, $key) $name -like '*AramHexHelper*' } $notifyLabel 4

# 程序名称缓存、兼容性记录、任务栏使用记录、跳转列表记录
Remove-RegValues 'Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache' $NameMatch (Tr '程序名称缓存' 'program name cache')
foreach ($sub in 'Compatibility Assistant\Store', 'Compatibility Assistant\Persisted', 'Layers') {
    Remove-RegValues "Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\$sub" $NameMatch (Tr '兼容性记录' 'compatibility records')
}
foreach ($sub in 'AppSwitched', 'AppLaunch', 'ShowJumpView', 'AppBadgeUpdated', 'AppBadgeCleared') {
    Remove-RegValues "Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\$sub" $NameMatch (Tr '任务栏使用记录' 'taskbar usage records')
}
Remove-RegValues 'Software\Microsoft\Windows\CurrentVersion\Search\JumplistData' $NameMatch (Tr '跳转列表记录' 'jump list records')

# 运行次数记录（UserAssist，值名是 ROT13 编码的路径）
$userAssist = $null
try { $userAssist = $HKCU.OpenSubKey('Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist') } catch { }
if ($userAssist) {
    foreach ($guid in $userAssist.GetSubKeyNames()) {
        Remove-RegValues "Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist\$guid\Count" {
            param($name, $key) Test-OurExe (ConvertFrom-Rot13 $name)
        } (Tr '运行次数记录' 'launch count records')
    }
    $userAssist.Close()
}

# 开机启动项：程序自己从不添加；如果手动加过、指向的程序已经删掉了，就一起删掉
$runNames = New-Object System.Collections.Generic.List[string]
$runLabel = Tr '开机启动项' 'startup entries'
Remove-RegValues 'Software\Microsoft\Windows\CurrentVersion\Run' {
    param($name, $key)
    $exe = Get-ExeFromCommand ([string]$key.GetValue($name, ''))
    $gone = $exe -and (Test-OurExe $exe) -and -not (Test-Path -LiteralPath $exe)
    if ($gone) { $runNames.Add($name) }
    $gone
} $runLabel
Remove-RegValues 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run' {
    param($name, $key) $runNames -contains $name
} $runLabel

# 以本程序命名的设置（现在的版本只在 Software\AramHexHelper 下记用户选的界面语言）
foreach ($name in $OwnNames) {
    try {
        $own = $HKCU.OpenSubKey("Software\$name")
        if ($own) {
            $own.Close()
            $HKCU.DeleteSubKeyTree("Software\$name", $false)
            $Cleaned.Add((Tr '程序设置' 'program settings'))
        }
    } catch { }
}
foreach ($base in $env:APPDATA, $env:LOCALAPPDATA) {
    if (-not $base) { continue }
    foreach ($name in $OwnNames) { Remove-WithRetry (Join-Path $base $name) }
}
# 云顶之弈助手的设置（选的段位）和头像、装备图标缓存（icons，装备图标在 icons\items 里）。只删它自己的这几样，
# 文件夹里还有别的（比如开发用的查询工具缓存 kit-cache）就把文件夹留着
if ($env:LOCALAPPDATA) {
    $tftData = Join-Path $env:LOCALAPPDATA 'tft-helper'
    if (Test-Path -LiteralPath $tftData -PathType Container) {
        foreach ($name in 'settings.json', 'settings.tmp', 'icons') { Remove-WithRetry (Join-Path $tftData $name) }
        [void](Remove-IfEmpty $tftData)
    }
}

# 以前从程序里卸载时留下的临时脚本
try {
    Get-ChildItem -LiteralPath ([System.IO.Path]::GetTempPath()) -Filter 'aram-helper-uninstall*.ps1' -File -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -ne $PSCommandPath } |
        ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force -ErrorAction SilentlyContinue }
} catch { }

# 指向本程序的快捷方式（桌面、开始菜单、启动文件夹）：指向刚删掉的这一份，或者指向的程序已经不在了，才删。
# 用 Shell.Application 读快捷方式的目标：WScript.Shell 处理不了系统代码页以外的字符
# （比如英文系统上的中文路径），读出来会是 ? 或者直接报错。
try {
    $shellApp = New-Object -ComObject Shell.Application
    $places = @(
        @{ Path = [Environment]::GetFolderPath('Desktop'); Recurse = $false },
        @{ Path = [Environment]::GetFolderPath('Programs'); Recurse = $true }   # 含“启动”文件夹
    )
    foreach ($place in $places) {
        if (-not $place.Path -or -not (Test-Path -LiteralPath $place.Path)) { continue }
        $recurse = [bool]$place.Recurse
        $links = @(Get-ChildItem -LiteralPath $place.Path -Filter '*.lnk' -File -Recurse:$recurse -ErrorAction SilentlyContinue)
        foreach ($group in ($links | Group-Object DirectoryName)) {
            $folder = $null
            try { $folder = $shellApp.NameSpace($group.Name) } catch { }
            if (-not $folder) { continue }
            foreach ($link in $group.Group) {
                $target = $null
                try {
                    $item = $folder.ParseName($link.Name)
                    if ($item -and $item.IsLink) { $target = [string]$item.GetLink.Path }
                } catch { }
                # 读不出目标、或者目标里有读坏的字符（?）时不动它
                if (-not (Test-OurExe $target) -or $target.Contains('?')) { continue }
                $ours = $target.StartsWith($AppPrefix, [System.StringComparison]::OrdinalIgnoreCase)
                if (-not $ours -and (Test-Path -LiteralPath $target)) { continue }   # 指向另一份还在的程序
                try {
                    Remove-Item -LiteralPath $link.FullName -Force -ErrorAction Stop
                    $Cleaned.Add((Tr '快捷方式' 'shortcuts'))
                } catch {
                    $Problems.Add((Tr "没能删掉快捷方式：$($link.FullName)" "Could not delete the shortcut: $($link.FullName)"))
                }
            }
        }
    }
} catch { }

# ---- 4. 结果 ----------------------------------------------------------------

$lines = @()
if ($Problems.Count -eq 0) {
    $lines += Tr "$($AppTitle)已经卸载。" "$AppTitle has been uninstalled."
} else {
    $lines += Tr "$($AppTitle)卸载完了，但有几处没处理好：" "$AppTitle was uninstalled, but a few things could not be cleaned up:"
    $lines += ($Problems | ForEach-Object { "· $_" })
    $lines += Tr '可以重启电脑后再运行一次卸载，或者手动删掉上面的文件。' 'You can restart the computer and run the uninstaller again, or delete the files above by hand.'
}
$lines += ''
$lines += Tr "删除了 $($Removed.Count) 项程序文件，清理了 $($Cleaned.Count) 条 Windows 记录。" "Deleted $($Removed.Count) program files and cleaned up $($Cleaned.Count) Windows records."
if ($LeftInFolder.Count -gt 0) {
    $lines += Tr "程序文件夹里还有不是本程序的文件，没有删：$AppDir（$($LeftInFolder -join '、')）" "The program folder still has files that are not part of this program, so it was kept: $AppDir ($($LeftInFolder -join ', '))"
}
$lines += Tr '没有动英雄联盟的任何文件；你导出的诊断文件也没有删。' 'No game files were touched, and diagnostic files you exported were kept.'
$lines += Tr '下载的压缩包（AramHexHelper-…-win64.zip）如果还在，可以自己删掉。' 'If the downloaded zip (AramHexHelper-...-win64.zip) is still around, you can delete it yourself.'
$lines += Tr '如果把它固定到了任务栏或“开始”，右键图标选“取消固定”就行。' 'If you pinned it to the taskbar or Start, right-click the icon and choose "Unpin from taskbar" or "Unpin from Start".'

if ($CleanupScript -and $PSCommandPath) {
    try { Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue } catch { }
}

$icon = 'Information'
if ($Problems.Count -gt 0) { $icon = 'Warning' }
Show-Box ($lines -join "`n") 'OK' $icon | Out-Null
if ($Problems.Count -gt 0) { exit 3 }
exit 0
