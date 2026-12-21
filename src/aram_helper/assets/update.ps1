<#
海克斯大乱斗助手 更新脚本

程序里点“检查更新”→“立即更新”时用，不要手动运行。程序已经把新版本下载好、核对过 SHA256、
解压到程序文件夹里的 _update\new，并让新版本跑过一遍自检，然后启动这个脚本、自己退出。脚本：
  1. 等程序退出（-WaitPid）；超时还没退出的、从这个文件夹打开的助手关掉。TftHelper.exe（和大乱斗助手共用
     _internal；v0.5.1 是一起打包的云顶之弈助手，之后的版本只是“云顶之弈助手已单独发布”的提示）开着的话也关掉，
     更新完再打开；
  2. 把程序文件夹里和新版本同名的东西（AramHexHelper.exe、TftHelper.exe、_internal、几个 .bat 和 txt）
     挪到 _update\old，再把 _update\new 里的挪进来。都在同一个磁盘里，只是改名，很快；
  3. 中间任何一步出错，就把挪过的全部挪回去，恢复成原来的版本；
  4. 打开新的（或恢复的）助手，删掉 _update。
不需要管理员权限，不碰英雄联盟的任何文件；程序文件夹里你自己放的文件不动。

界面语言（中文 / English）用程序传进来的 -Lang；没给时看环境变量 ARAM_HELPER_LANG，再没有就按 Windows 显示语言。
更新完打开新版本时把语言也传过去（环境变量 ARAM_HELPER_LANG），新版本和更新前用同一种语言。

退出码：0 更新完成；2 文件夹或新版本不对，什么都没动；3 程序一直没退出，什么都没动；
        4 更新失败，已经恢复原来的版本；5 更新失败，恢复时也出了问题（旧文件留在 _update\old）。
这个文件必须保存成带 BOM 的 UTF-8，Windows PowerShell 5.1 才能读对里面的中文。
中文引号“”只能写在单引号字符串或注释里：PowerShell 把它们当成英文双引号，写在双引号字符串里会把字符串提前截断。
#>
param(
    [Parameter(Mandatory = $true)][string]$AppDir,
    [int]$WaitPid = 0,          # 先等这个进程（程序自己）退出
    [string]$FromVersion = '',  # 更新前的版本号：成功后告诉新版本（环境变量 ARAM_HELPER_UPDATED_FROM）
    [string]$ToVersion = '',
    [int]$WaitSeconds = 30,     # 等程序自己退出多久，之后把它关掉
    [int]$RetrySeconds = 15,    # 文件被占用（比如杀毒软件正在扫描新文件）时重试多久
    [switch]$Silent,            # 不弹任何窗口，结果打印出来（自动测试用）
    [switch]$NoLaunch,          # 完成后不打开程序（自动测试用）
    [switch]$CleanupScript,     # 结束时删掉脚本自己（程序会先把脚本复制到临时文件夹再运行）
    [string]$Lang = ''          # 界面语言 zh-CN / en-US
)

$ErrorActionPreference = 'Stop'

function Get-UiLanguage {
    foreach ($value in $Lang, $env:ARAM_HELPER_LANG) {
        if ($value -like 'zh*') { return 'zh-CN' }
        if ($value -like 'en*') { return 'en-US' }
    }
    if ([System.Globalization.CultureInfo]::CurrentUICulture.Name -like 'zh*') { return 'zh-CN' }
    return 'en-US'
}
$UiLanguage = Get-UiLanguage
$English = $UiLanguage -eq 'en-US'
# 按界面语言选一句：Tr '中文' 'English'
function Tr([string]$Zh, [string]$En) {
    if ($English) { return $En }
    return $Zh
}

$ExeName = 'AramHexHelper.exe'
$ProcessName = 'AramHexHelper'
$TftExeName = 'TftHelper.exe'
$TftProcessName = 'TftHelper'
$AppTitle = Tr '海克斯大乱斗助手' 'ARAM Mayhem Helper'
$BoxTitle = Tr "$AppTitle - 更新" "$AppTitle - Update"
$ReleasesUrl = 'https://github.com/HHCreator/aram-hextech-helper/releases/latest'
$TryAgain = Tr '可以在程序里再点一次“检查更新”，或者到下载页手动下载：' 'You can click "Check for updates" in the helper again, or download it by hand from the download page:'

function Show-Box([string]$Text, [string]$Icon = 'Information') {
    if ($Silent) {
        Write-Host $Text
        return
    }
    Add-Type -AssemblyName System.Windows.Forms
    $owner = New-Object System.Windows.Forms.Form
    $owner.TopMost = $true   # 没有控制台窗口时，对话框也要显示在最前面
    try {
        [void][System.Windows.Forms.MessageBox]::Show($owner, $Text, $BoxTitle, 'OK', $Icon)
    } finally {
        $owner.Dispose()
    }
}

function Finish([int]$Code) {
    if ($CleanupScript -and $PSCommandPath) {
        try { Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue } catch { }
    }
    exit $Code
}

function Get-ErrorText($ErrorRecord) {
    $exc = $ErrorRecord.Exception
    while ($exc.InnerException) { $exc = $exc.InnerException }
    return $exc.Message
}

# ---- 0. 确认是本程序的文件夹，新版本也在 ------------------------------------

try {
    $AppDir = [System.IO.Path]::GetFullPath($AppDir.Trim().Trim('"'))
} catch {
    Show-Box (Tr "文件夹路径不对，没有更新：`n$AppDir" "The folder path is not valid. Nothing was updated:`n$AppDir") 'Warning'
    Finish 2
}
if ($AppDir.Length -gt 3) { $AppDir = $AppDir.TrimEnd('\') }

$ExePath = Join-Path $AppDir $ExeName
$TftExePath = Join-Path $AppDir $TftExeName
$UpdateDir = Join-Path $AppDir '_update'
$NewDir = Join-Path $UpdateDir 'new'
$OldDir = Join-Path $UpdateDir 'old'
$Target = if ($ToVersion) { "$AppTitle v$ToVersion" } else { Tr "新版本的$AppTitle" "the new version of $AppTitle" }

# 先离开程序文件夹（当前目录在里面时，里面的东西挪不动）
try { [System.IO.Directory]::SetCurrentDirectory([System.IO.Path]::GetTempPath()) } catch { }
try { Set-Location -LiteralPath ([System.IO.Path]::GetTempPath()) } catch { }

$IsOurs = (Test-Path -LiteralPath $ExePath -PathType Leaf) -or
          (Test-Path -LiteralPath (Join-Path $AppDir '_internal\aram_helper') -PathType Container)
$NewReady = (Test-Path -LiteralPath (Join-Path $NewDir $ExeName) -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $NewDir '_internal\aram_helper') -PathType Container)
if (-not $IsOurs -or -not $NewReady) {
    Show-Box (Tr "没找到要更新的程序或者下载好的新版本，什么都没动：`n$AppDir`n`n$TryAgain`n$ReleasesUrl" "Could not find the program to update or the downloaded new version. Nothing was changed:`n$AppDir`n`n$TryAgain`n$ReleasesUrl") 'Warning'
    Finish 2
}

# ---- 1. 等程序退出 ----------------------------------------------------------

if ($WaitPid -gt 0) {
    try { Wait-Process -Id $WaitPid -Timeout $WaitSeconds -ErrorAction Stop } catch { }
}

# 从这个文件夹（包括 _update 里的新版本）打开的大乱斗助手和云顶之弈助手
function Get-OurProcesses {
    $updatePrefix = $UpdateDir + '\'
    @(Get-Process -Name $ProcessName, $TftProcessName -ErrorAction SilentlyContinue | Where-Object {
        $path = $null
        try { $path = [System.IO.Path]::GetFullPath($_.Path) } catch { }
        $path -and (($path -ieq $ExePath) -or ($path -ieq $TftExePath) -or
                    $path.StartsWith($updatePrefix, [System.StringComparison]::OrdinalIgnoreCase))
    })
}

# 云顶之弈助手开着的话，更新完（或者恢复原来的版本后）再打开它
$RestartTft = $false
foreach ($proc in (Get-OurProcesses)) {
    if ($proc.ProcessName -ieq $TftProcessName) { $RestartTft = $true }
    try {
        Stop-Process -Id $proc.Id -Force -ErrorAction Stop
        [void]$proc.WaitForExit(5000)
    } catch { }
}
if ((Get-OurProcesses).Count -gt 0) {
    try { Remove-Item -LiteralPath $UpdateDir -Recurse -Force -ErrorAction SilentlyContinue } catch { }
    if ($English) {
        $text = "$AppTitle did not exit, so nothing was updated. The current version still works.`n" +
                'You can quit the helper from the tray menu first, then open it and click "Check for updates" again.'
    } else {
        $text = "$AppTitle 一直没有退出，没有更新，原来的版本照常能用。`n" +
                '可以先从托盘菜单退出助手，再打开它点一次“检查更新”。'
    }
    Show-Box $text 'Warning'
    Finish 3
}

# ---- 2. 旧的挪走，新的挪进来 ------------------------------------------------

# 同一个磁盘里改名。文件刚被关掉、或者杀毒软件正在扫描时可能还被占用一小会儿，等一等再试
function Move-WithRetry([string]$From, [string]$To) {
    $deadline = (Get-Date).AddSeconds($RetrySeconds)
    while ($true) {
        try {
            if (Test-Path -LiteralPath $From -PathType Container) {
                [System.IO.Directory]::Move($From, $To)
            } else {
                [System.IO.File]::Move($From, $To)
            }
            return
        } catch {
            if ((Get-Date) -ge $deadline) {
                $reason = Get-ErrorText $_
                throw (Tr "挪不动 $From（$reason）" "Could not move $From ($reason)")
            }
            Start-Sleep -Milliseconds 500
        }
    }
}

function Remove-WithRetry([string]$Path) {
    for ($i = 0; $i -lt 20; $i++) {
        if (-not (Test-Path -LiteralPath $Path)) { return $true }
        try { Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop } catch { }
        if (-not (Test-Path -LiteralPath $Path)) { return $true }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

function Start-App {
    if ($NoLaunch) { return }
    if (Test-Path -LiteralPath $ExePath -PathType Leaf) {
        try { Start-Process -FilePath $ExePath -WorkingDirectory $AppDir } catch { }
    }
    if ($RestartTft -and (Test-Path -LiteralPath $TftExePath -PathType Leaf)) {
        try { Start-Process -FilePath $TftExePath -WorkingDirectory $AppDir } catch { }
    }
}

$Names = @(Get-ChildItem -LiteralPath $NewDir -Force | Select-Object -ExpandProperty Name | Where-Object { $_ -ine '_update' })
# 两个 exe（AramHexHelper.exe 放最后）和其余的东西
$Exes = @(@($Names | Where-Object { $_ -like '*.exe' -and $_ -ine $ExeName } | Sort-Object) + @($ExeName))
$Others = @($Names | Where-Object { $_ -notlike '*.exe' } | Sort-Object)
# 旧的先挪 exe（挪走以后就打不开半新半旧的程序），新的最后挪 exe（别的都到位了才能打开）
$OldOrder = $Exes + $Others
$NewOrder = $Others + $Exes

$MovedOld = New-Object System.Collections.Generic.List[string]
$MovedNew = New-Object System.Collections.Generic.List[string]
$Failure = $null
try {
    if (Test-Path -LiteralPath $OldDir) {
        Remove-Item -LiteralPath $OldDir -Recurse -Force -ErrorAction Stop
    }
    New-Item -ItemType Directory -Path $OldDir -ErrorAction Stop | Out-Null
    foreach ($name in $OldOrder) {
        $current = Join-Path $AppDir $name
        if (Test-Path -LiteralPath $current) {
            Move-WithRetry $current (Join-Path $OldDir $name)
            $MovedOld.Add($name)
        }
    }
    foreach ($name in $NewOrder) {
        Move-WithRetry (Join-Path $NewDir $name) (Join-Path $AppDir $name)
        $MovedNew.Add($name)
    }
} catch {
    $Failure = Get-ErrorText $_
}

# 打开的程序（新版本，或者恢复的原来的版本）和更新前用同一种语言
$env:ARAM_HELPER_LANG = $UiLanguage

if (-not $Failure) {
    $env:ARAM_HELPER_UPDATED_FROM = $FromVersion
    Start-App
    [void](Remove-WithRetry $UpdateDir)
    if ($Silent) { Write-Host (Tr "已更新到 $Target" "Updated to $Target") }
    Finish 0
}

# ---- 3. 出错了：全部挪回去 --------------------------------------------------

$RollbackProblems = New-Object System.Collections.Generic.List[string]
for ($i = $MovedNew.Count - 1; $i -ge 0; $i--) {
    $name = $MovedNew[$i]
    $path = Join-Path $AppDir $name
    try {
        Move-WithRetry $path (Join-Path $NewDir $name)
    } catch {
        if (-not (Remove-WithRetry $path)) { $RollbackProblems.Add((Tr "新版本的 $name 拿不走" "Could not take out the new version's $name")) }
    }
}
for ($i = $MovedOld.Count - 1; $i -ge 0; $i--) {
    $name = $MovedOld[$i]
    try {
        Move-WithRetry (Join-Path $OldDir $name) (Join-Path $AppDir $name)
    } catch {
        $reason = Get-ErrorText $_
        $RollbackProblems.Add((Tr "原来的 $name 挪不回去（$reason）" "Could not move the original $name back ($reason)"))
    }
}

if ($RollbackProblems.Count -eq 0) {
    [void](Remove-WithRetry $UpdateDir)
    if ($English) {
        $text = "Could not update to $Target. The original version has been restored and works as before.`n`n" +
                "Reason: $Failure`n`nYou can restart the computer and try again. $TryAgain`n$ReleasesUrl"
    } else {
        $text = "没能更新到 $Target，已经恢复成原来的版本，可以照常使用。`n`n原因：$Failure`n`n" +
                "可以重启电脑后再试一次。$TryAgain`n$ReleasesUrl"
    }
    Show-Box $text 'Warning'
    Start-App
    Finish 4
}

# 恢复也出了问题：旧文件还在 _update\old 里，不能删
$problemLines = ($RollbackProblems | ForEach-Object { "· $_" }) -join "`n"
if ($English) {
    $text = "Could not update to $Target, and restoring the original version also ran into problems:`n$problemLines" +
            "`n`nWhy the update failed: $Failure`n`nThe original files are in: $OldDir`n" +
            "Please download it again from the download page and unzip it into a new folder:`n$ReleasesUrl"
} else {
    $text = "没能更新到 $Target，恢复原来的版本时也出了问题：`n$problemLines" +
            "`n`n更新失败的原因：$Failure`n`n原来的文件在：$OldDir`n" +
            "请到下载页重新下载，解压到新的文件夹：`n$ReleasesUrl"
}
Show-Box $text 'Error'
Finish 5
