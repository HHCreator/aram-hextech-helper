<#
在 GitHub Actions 的 Windows 上把卸载实际跑一遍（build.yml 调用，不要在自己电脑上运行）。

把打包好的程序复制两份到带中文、空格和括号的路径里，造一些 Windows 会记下的痕迹（同时造一些别的程序的
痕迹作对照），然后：
  0. 像用户一样双击 A 的“创建快捷方式.bat”：桌面和开始菜单里要出现指向 A 的“海克斯大乱斗助手”；
  A. 启动程序和 TftHelper.exe（云顶之弈助手已单独发布的提示），像用户一样双击“卸载.bat”：两个都要被关掉，
     文件夹（连同外面以压缩包命名的那层）要被删掉，上面建的快捷方式也要删掉；单独的云顶之弈助手的设置和
     图标缓存（%LOCALAPPDATA%\tft-helper）不是本程序的，要留着；
  B. 文件夹里多放一个用户自己的文件，从“程序里卸载”的方式（-WaitPid）运行脚本：
     程序文件删掉，用户文件和文件夹留着。
最后检查只有本程序的痕迹被清理，别的程序的都还在。TftHelper.exe 这个名字别的程序也可能用，所以 A 卸载时
B 的 TftHelper.exe 的记录要留着，B 卸载时才清理。
Actions 的 Windows 是英文系统：用环境变量 ARAM_HELPER_LANG 把程序和脚本定成中文界面（中文快捷方式名字），
英文界面单独查：B 用英文界面建快捷方式（名字是“ARAM Mayhem Helper”），B 的卸载和“不是本程序的文件夹”也用英文跑一遍。
#>
param([Parameter(Mandatory = $true)][string]$Dist)

$ErrorActionPreference = 'Stop'
trap {
    Write-Host "测试脚本本身出错：$($_.Exception.Message)"
    Write-Host $_.InvocationInfo.PositionMessage
    Write-Host $_.ScriptStackTrace
    exit 1
}
$Dist = (Resolve-Path -LiteralPath $Dist).Path
$env:ARAM_HELPER_LANG = 'zh-CN'   # 下面启动的程序和卸载脚本都用中文界面（英文的单独指定）
$tempBase = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [System.IO.Path]::GetTempPath() }
$root = Join-Path $tempBase '卸载 测试 (中文)'
$parentA = Join-Path $root 'AramHexHelper-v0.0.0-win64'
$appA = Join-Path $parentA 'AramHexHelper'
$appB = Join-Path $root '我的 助手'
if (Test-Path -LiteralPath $root) { Remove-Item -LiteralPath $root -Recurse -Force }
New-Item -ItemType Directory -Force -Path $parentA | Out-Null
Copy-Item -LiteralPath $Dist -Destination $appA -Recurse
Copy-Item -LiteralPath $Dist -Destination $appB -Recurse
$exeA = Join-Path $appA 'AramHexHelper.exe'
$exeB = Join-Path $appB 'AramHexHelper.exe'
$tftA = Join-Path $appA 'TftHelper.exe'
$tftB = Join-Path $appB 'TftHelper.exe'
$other = 'C:\keep\other.exe'

$failures = New-Object System.Collections.Generic.List[string]
function Check([bool]$Ok, [string]$What) {
    if ($Ok) { Write-Host "OK    $What" } else { Write-Host "FAIL  $What"; $failures.Add($What) }
}

$HKCU = [Microsoft.Win32.Registry]::CurrentUser
function Set-Value([string]$Sub, [string]$Name, $Value, [Microsoft.Win32.RegistryValueKind]$Kind = 'String') {
    $k = $HKCU.CreateSubKey($Sub); $k.SetValue($Name, $Value, $Kind); $k.Close()
}
function Test-Value([string]$Sub, [string]$Name) {
    $k = $HKCU.OpenSubKey($Sub)
    if (-not $k) { return $false }
    try { return [bool]($k.GetValueNames() -contains $Name) } finally { $k.Close() }
}
function Test-Key([string]$Sub) {
    $k = $HKCU.OpenSubKey($Sub)
    if ($k) { $k.Close(); return $true }
    return $false
}
function ConvertTo-Rot13([string]$Text) {
    -join ($Text.ToCharArray() | ForEach-Object {
        $c = [int]$_
        if ($c -ge 65 -and $c -le 90) { [char](65 + ($c - 65 + 13) % 26) }
        elseif ($c -ge 97 -and $c -le 122) { [char](97 + ($c - 97 + 13) % 26) }
        else { $_ }
    })
}

# ---- 打包结果里该有的文件 ----
foreach ($name in 'AramHexHelper.exe', 'TftHelper.exe', '创建快捷方式.bat', '卸载.bat', '使用说明.txt',
                  '_internal\aram_helper\assets\uninstall.ps1') {
    Check (Test-Path -LiteralPath (Join-Path $appA $name)) "打包结果里有 $name"
}
foreach ($bat in '创建快捷方式.bat', '卸载.bat') {
    $batBytes = [System.IO.File]::ReadAllBytes((Join-Path $appA $bat))
    Check (-not ($batBytes | Where-Object { $_ -gt 127 })) "$bat 只有 ASCII"
    Check ([System.Text.Encoding]::ASCII.GetString($batBytes).Contains("`r`n")) "$bat 是 CRLF 换行"
}
$ps1A = Join-Path $appA '_internal\aram_helper\assets\uninstall.ps1'
$ps1Bytes = [System.IO.File]::ReadAllBytes($ps1A)
Check ($ps1Bytes[0] -eq 0xEF -and $ps1Bytes[1] -eq 0xBB -and $ps1Bytes[2] -eq 0xBF) 'uninstall.ps1 带 BOM'

# ---- Windows 记录里写成 {GUID}\... 的常用文件夹能换回真实路径（用脚本里的函数，“下载”文件夹）----
$ast = [System.Management.Automation.Language.Parser]::ParseFile($ps1A, [ref]$null, [ref]$null)
$resolver = $ast.Find({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Resolve-KnownFolder' }, $true)
. ([scriptblock]::Create($resolver.Extent.Text))
$downloads = Join-Path $env:USERPROFILE 'Downloads'
New-Item -ItemType Directory -Force -Path $downloads | Out-Null
$resolved = Resolve-KnownFolder '{374DE290-123F-4565-9164-39C4925E467B}\x\TftHelper.exe'
Check ($resolved -ieq "$downloads\x\TftHelper.exe") "{GUID} 形式的下载文件夹换回了真实路径（$resolved）"
Check ((Resolve-KnownFolder 'C:\x\TftHelper.exe') -eq 'C:\x\TftHelper.exe') '普通路径原样不动'

# ---- 不是本程序的文件夹：拒绝，什么都不删 ----
$stranger = Join-Path $root '别的文件夹'
New-Item -ItemType Directory -Force -Path $stranger | Out-Null
Set-Content -LiteralPath (Join-Path $stranger 'keep.txt') -Value 'x'
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ps1A -AppDir $stranger -Silent
Check ($LASTEXITCODE -eq 2) "不是本程序的文件夹时退出码是 2（实际 $LASTEXITCODE）"
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ps1A -AppDir $stranger -Silent -Lang en-US
Check ($LASTEXITCODE -eq 2) "英文界面：不是本程序的文件夹时退出码是 2（实际 $LASTEXITCODE）"
Check (Test-Path -LiteralPath (Join-Path $stranger 'keep.txt')) '不是本程序的文件夹里的文件没被删'

# ---- 造痕迹：本程序的（应该被清理）和别的程序的（应该留着） ----
# 程序名称缓存（MuiCache）是 Windows 自己维护的：新机器上第一次用 ShellExecute 启动程序时会初始化它，
# 也可能清掉指向不存在文件的记录。2026-12-05 打 v0.3.1 标签时，“别的程序的名称缓存还在”偶尔失败，多半就是这个原因
# （同一个提交在 PR 上是通过的，卸载脚本只删带 AramHexHelper.exe 的记录）。
# 所以先启动一次程序让 Windows 把缓存初始化好，别的程序那条用一个真实存在的 exe。
Start-Process -FilePath "$env:SystemRoot\System32\cmd.exe" -ArgumentList '/c', 'exit' -WindowStyle Hidden -Wait
$otherMui = "$env:SystemRoot\System32\notepad.exe"
$mui = 'Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache'
Set-Value $mui "$exeA.FriendlyAppName" '海克斯大乱斗助手'
Set-Value $mui "$otherMui.FriendlyAppName" 'Other'
Set-Value $mui "$tftA.FriendlyAppName" '云顶之弈助手'
Set-Value $mui "$tftB.FriendlyAppName" '云顶之弈助手'
$store = 'Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store'
Set-Value $store $exeA ([byte[]](1, 2, 3)) 'Binary'
Set-Value $store $other ([byte[]](1, 2, 3)) 'Binary'
$tray = 'Control Panel\NotifyIconSettings'
Set-Value "$tray\9990001" 'ExecutablePath' $exeA
Set-Value "$tray\9990002" 'ExecutablePath' $other
$notify = 'Software\Microsoft\Windows\CurrentVersion\Notifications\Settings'
Set-Value "$notify\Test.AramHexHelper.exe" 'Enabled' 1 'DWord'
Set-Value "$notify\Test.KeepOther" 'Enabled' 1 'DWord'
$ua = 'Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist\{CEBFF5CD-ACE2-4F4F-9178-9926F41749EA}\Count'
Set-Value $ua (ConvertTo-Rot13 $exeA) (New-Object byte[] 72) 'Binary'
Set-Value $ua (ConvertTo-Rot13 $other) (New-Object byte[] 72) 'Binary'
Set-Value $ua (ConvertTo-Rot13 $tftA) (New-Object byte[] 72) 'Binary'
Set-Value $ua (ConvertTo-Rot13 $tftB) (New-Object byte[] 72) 'Binary'
# 别的程序也叫 TftHelper.exe：不在 A、B 里，要留着
$otherTft = 'C:\keep\TftHelper.exe'
Set-Value $ua (ConvertTo-Rot13 $otherTft) (New-Object byte[] 72) 'Binary'
$run = 'Software\Microsoft\Windows\CurrentVersion\Run'
$approved = 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'
Set-Value $run 'AramHexHelperTestA' "`"$exeA`" --tray"
Set-Value $approved 'AramHexHelperTestA' ([byte[]](2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)) 'Binary'
Set-Value $run 'AramHexHelperTestB' "`"$exeB`""
Set-Value $run 'KeepOtherTest' "`"$other`""
foreach ($name in '海克斯大乱斗助手', 'AramHexHelper') { Set-Value "Software\$name" 'Test' 1 'DWord' }
$qtCache = Join-Path $env:LOCALAPPDATA '海克斯大乱斗助手\cache'
New-Item -ItemType Directory -Force -Path $qtCache | Out-Null
# 单独的云顶之弈助手（HHCreator/tft-helper）的设置和图标缓存：不是本程序的，都要留着
$tftData = Join-Path $env:LOCALAPPDATA 'tft-helper'
New-Item -ItemType Directory -Force -Path (Join-Path $tftData 'icons\items'), (Join-Path $tftData 'kit-cache') | Out-Null
Set-Content -LiteralPath (Join-Path $tftData 'settings.json') -Value '{"rank": "PLATINUM+"}'
Set-Content -LiteralPath (Join-Path $tftData 'icons\tft16_jinx.png') -Value 'x'
Set-Content -LiteralPath (Join-Path $tftData 'icons\items\tft_item_infinityedge.png') -Value 'x'
Set-Content -LiteralPath (Join-Path $tftData 'kit-cache\keep.json') -Value '{}'

$desktop = [Environment]::GetFolderPath('Desktop')
New-Item -ItemType Directory -Force -Path $desktop | Out-Null
$programs = [Environment]::GetFolderPath('Programs')
$shellApp = New-Object -ComObject Shell.Application
$wsh = New-Object -ComObject WScript.Shell
$linkWork = Join-Path $tempBase 'link-work'
New-Item -ItemType Directory -Force -Path $linkWork | Out-Null
$script:linkCount = 0
function Get-LinkTarget([string]$Path) {
    $shellApp.NameSpace((Split-Path -Parent $Path)).ParseName((Split-Path -Leaf $Path)).GetLink.Path
}
# WScript.Shell 处理不了系统代码页以外的字符（英文系统上的中文路径），只用它在纯英文路径里建一个空壳，
# 再用 Shell.Application 改成中文目标，最后挪到中文名字下面。
function New-Link([string]$Path, [string]$Target) {
    $script:linkCount++
    $name = "link$($script:linkCount).lnk"
    $tmp = Join-Path $linkWork $name
    $l = $wsh.CreateShortcut($tmp); $l.TargetPath = "$env:SystemRoot\System32\notepad.exe"; $l.Save()
    $link = $shellApp.NameSpace($linkWork).ParseName($name).GetLink
    $link.Path = $Target
    $link.Save()
    Move-Item -LiteralPath $tmp -Destination $Path -Force
    $check = Get-LinkTarget $Path
    if ($check -ne $Target) { throw "快捷方式的目标没写对：$check" }
}
$linkA = Join-Path $desktop '海克斯大乱斗助手 测试A.lnk'
$linkB = Join-Path $programs '海克斯大乱斗助手 测试B.lnk'
$linkOther = Join-Path $desktop '别的程序 测试.lnk'
New-Link $linkA $exeA
New-Link $linkB $exeB
New-Link $linkOther "$env:SystemRoot\System32\notepad.exe"

# ---- 0：双击 A 的“创建快捷方式.bat”（-quiet：不弹窗、不接着打开程序） ----
$ourDesktopLink = Join-Path $desktop '海克斯大乱斗助手.lnk'
$ourStartLink = Join-Path $programs '海克斯大乱斗助手.lnk'
foreach ($link in $ourDesktopLink, $ourStartLink) { Remove-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue }
function Test-LinkTo([string]$Link, [string]$Exe) {
    if (-not (Test-Path -LiteralPath $Link)) { return $false }
    try { return (Get-LinkTarget $Link) -ieq $Exe } catch { return $false }
}
Start-Process -FilePath (Join-Path $appA '创建快捷方式.bat') -ArgumentList '--quiet' -WorkingDirectory $appA
$deadline = (Get-Date).AddSeconds(90)
while ((Get-Date) -lt $deadline -and -not ((Test-LinkTo $ourDesktopLink $exeA) -and (Test-LinkTo $ourStartLink $exeA))) {
    Start-Sleep -Milliseconds 500
}
Check (Test-LinkTo $ourDesktopLink $exeA) '创建快捷方式.bat 在桌面建了指向 A 的快捷方式'
Check (Test-LinkTo $ourStartLink $exeA) '创建快捷方式.bat 在开始菜单建了指向 A 的快捷方式'
# 再建一次（已经有了）不出错；exe 自己会读回快捷方式检查指向，读不对时退出码不是 0
$again = Start-Process -FilePath $exeA -ArgumentList '--create-shortcuts', '--quiet' -Wait -PassThru
Check ($again.ExitCode -eq 0) "快捷方式已经有了时再建一次，退出码是 0（实际 $($again.ExitCode)）"

# ---- 0（英文界面）：B 建的快捷方式用英文名字；A 卸载时不动，B 卸载时删掉 ----
$enDesktopLink = Join-Path $desktop 'ARAM Mayhem Helper.lnk'
$enStartLink = Join-Path $programs 'ARAM Mayhem Helper.lnk'
foreach ($link in $enDesktopLink, $enStartLink) { Remove-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue }
$env:ARAM_HELPER_LANG = 'en-US'
$english = Start-Process -FilePath $exeB -ArgumentList '--create-shortcuts', '--quiet' -Wait -PassThru
$env:ARAM_HELPER_LANG = 'zh-CN'
Check ($english.ExitCode -eq 0) "英文界面建快捷方式，退出码是 0（实际 $($english.ExitCode)）"
Check (Test-LinkTo $enDesktopLink $exeB) '英文界面在桌面建了指向 B 的 ARAM Mayhem Helper'
Check (Test-LinkTo $enStartLink $exeB) '英文界面在开始菜单建了指向 B 的 ARAM Mayhem Helper'
Check (Test-LinkTo $ourDesktopLink $exeA) '英文界面没有动指向 A 的中文名字快捷方式'

# ---- A：程序在运行，双击“卸载.bat” ----
$procA = Start-Process -FilePath $exeA -PassThru
$tftProcA = Start-Process -FilePath $tftA -PassThru
Start-Sleep -Seconds 8
$runningA = -not $procA.HasExited
$tftRunningA = -not $tftProcA.HasExited
Write-Host "程序 A 启动后在运行：$runningA；A 的 TftHelper.exe（提示）在运行：$tftRunningA"
Check $tftRunningA 'A 的 TftHelper.exe 能打开（提示框等着点，启动 8 秒后还在运行）'

$batA = Join-Path $appA '卸载.bat'
Start-Process -FilePath $batA -ArgumentList '-Silent' -WorkingDirectory $appA
# .bat 用 start 另开 PowerShell 后马上退出；找到那个 PowerShell 等它做完
$deadline = (Get-Date).AddSeconds(120)
$seen = $false
while ((Get-Date) -lt $deadline) {
    $workers = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains($appA) })
    if ($workers.Count -gt 0) { $seen = $true }
    elseif ($seen -or -not (Test-Path -LiteralPath $exeA)) { break }
    Start-Sleep -Milliseconds 500
}
Start-Sleep -Seconds 1
Check ($seen -or -not (Test-Path -LiteralPath $exeA)) '卸载.bat 启动了卸载脚本'
if ($runningA) { Check $procA.HasExited '正在运行的程序被关掉了' }
if ($tftRunningA) { Check $tftProcA.HasExited '正在运行的 TftHelper.exe 被关掉了' }
Check (-not (Test-Path -LiteralPath $appA)) "程序文件夹 A 被删掉了"
Check (-not (Test-Path -LiteralPath $parentA)) '外面以压缩包命名的空文件夹也被删掉了'
Check (Test-Path -LiteralPath $root) '再外面一层不是本程序的文件夹留着'
Check (Test-Path -LiteralPath $exeB) '另一份程序 B 没被动'

Check (-not (Test-Value $mui "$exeA.FriendlyAppName")) '清理了程序名称缓存'
Check (Test-Value $mui "$otherMui.FriendlyAppName") '别的程序的名称缓存还在'
Check (-not (Test-Value $store $exeA)) '清理了兼容性记录'
Check (Test-Value $store $other) '别的程序的兼容性记录还在'
Check (-not (Test-Key "$tray\9990001")) '清理了托盘图标设置'
Check (Test-Key "$tray\9990002") '别的程序的托盘图标设置还在'
Check (-not (Test-Key "$notify\Test.AramHexHelper.exe")) '清理了通知设置'
Check (Test-Key "$notify\Test.KeepOther") '别的程序的通知设置还在'
Check (-not (Test-Value $ua (ConvertTo-Rot13 $exeA))) '清理了运行次数记录'
Check (Test-Value $ua (ConvertTo-Rot13 $other)) '别的程序的运行次数记录还在'
Check (-not (Test-Value $run 'AramHexHelperTestA')) '删掉了指向已删除程序的开机启动项'
Check (-not (Test-Value $approved 'AramHexHelperTestA')) '删掉了对应的启动项开关'
Check (Test-Value $run 'AramHexHelperTestB') '指向另一份还在的程序的开机启动项留着'
Check (Test-Value $run 'KeepOtherTest') '别的程序的开机启动项还在'
Check (-not (Test-Key 'Software\海克斯大乱斗助手') -and -not (Test-Key 'Software\AramHexHelper')) '删掉了以程序命名的设置'
Check (-not (Test-Path -LiteralPath (Split-Path -Parent $qtCache))) '删掉了以程序命名的缓存文件夹'
Check (-not (Test-Value $mui "$tftA.FriendlyAppName")) '清理了 A 的云顶之弈助手的程序名称缓存'
Check (Test-Value $mui "$tftB.FriendlyAppName") 'B 的云顶之弈助手的程序名称缓存还在'
Check (-not (Test-Value $ua (ConvertTo-Rot13 $tftA))) '清理了 A 的云顶之弈助手的运行次数记录'
Check (Test-Value $ua (ConvertTo-Rot13 $tftB)) 'B 的云顶之弈助手的运行次数记录还在'
Check (Test-Value $ua (ConvertTo-Rot13 $otherTft)) '别的程序的 TftHelper.exe 的运行次数记录还在'
Check (Test-Path -LiteralPath (Join-Path $tftData 'settings.json')) '单独的云顶之弈助手的设置留着'
Check (Test-Path -LiteralPath (Join-Path $tftData 'icons\items\tft_item_infinityedge.png')) '单独的云顶之弈助手的图标缓存留着'
Check (Test-Path -LiteralPath (Join-Path $tftData 'kit-cache\keep.json')) '云顶之弈助手文件夹里别的东西留着'
Check (-not (Test-Path -LiteralPath $linkA)) '删掉了指向已删除程序的快捷方式'
Check (Test-Path -LiteralPath $linkB) '指向另一份还在的程序的快捷方式留着'
Check (Test-Path -LiteralPath $linkOther) '别的程序的快捷方式还在'
Check (-not (Test-Path -LiteralPath $ourDesktopLink)) '删掉了程序建的桌面快捷方式'
Check (-not (Test-Path -LiteralPath $ourStartLink)) '删掉了程序建的开始菜单快捷方式'
Check ((Test-LinkTo $enDesktopLink $exeB) -and (Test-LinkTo $enStartLink $exeB)) '指向 B 的英文名字快捷方式留着'

# ---- B：文件夹里有用户自己的文件，从程序里卸载（-WaitPid，程序不退出时脚本会把它关掉） ----
$notes = Join-Path $appB '我的笔记.txt'
Set-Content -LiteralPath $notes -Value 'keep me'
# 在线更新没弄完时留下的文件夹，也要删掉
New-Item -ItemType Directory -Force -Path (Join-Path $appB '_update\new') | Out-Null
Set-Content -LiteralPath (Join-Path $appB '_update\new\x.txt') -Value 'x'
$procB = Start-Process -FilePath $exeB -PassThru
Start-Sleep -Seconds 8
$runningB = -not $procB.HasExited
Write-Host "程序 B 启动后在运行：$runningB"
$tempScript = Join-Path ([System.IO.Path]::GetTempPath()) "aram-helper-uninstall-$($procB.Id).ps1"
Copy-Item -LiteralPath (Join-Path $appB '_internal\aram_helper\assets\uninstall.ps1') -Destination $tempScript
# 英文界面（和英文界面的程序里点“Uninstall…”一样，程序会传 -Lang en-US）
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $tempScript -AppDir $appB -WaitPid $procB.Id -Yes -Silent -CleanupScript -Lang en-US
Check ($LASTEXITCODE -eq 0) "B 卸载退出码是 0（实际 $LASTEXITCODE）"
if ($runningB) { Check $procB.HasExited '程序 B 被关掉了' }
foreach ($name in 'AramHexHelper.exe', 'TftHelper.exe', '_internal', '创建快捷方式.bat', '卸载.bat', '使用说明.txt', '_update') {
    Check (-not (Test-Path -LiteralPath (Join-Path $appB $name))) "B 里的 $name 被删掉了"
}
Check (-not (Test-Value $mui "$tftB.FriendlyAppName")) '清理了 B 的云顶之弈助手的程序名称缓存'
Check (-not (Test-Value $ua (ConvertTo-Rot13 $tftB))) '清理了 B 的云顶之弈助手的运行次数记录'
Check (Test-Value $ua (ConvertTo-Rot13 $otherTft)) 'B 卸载后别的程序的 TftHelper.exe 的记录还在'
Check (Test-Path -LiteralPath $notes) '用户自己的文件留着'
Check (-not (Test-Path -LiteralPath $tempScript)) '临时卸载脚本删掉了自己'
Check (-not (Test-Value $run 'AramHexHelperTestB')) 'B 的开机启动项删掉了'
Check (-not (Test-Path -LiteralPath $linkB)) 'B 的快捷方式删掉了'
Check (-not (Test-Path -LiteralPath $enDesktopLink) -and -not (Test-Path -LiteralPath $enStartLink)) 'B 的英文名字快捷方式删掉了'

# ---- 收拾测试留下的对照项 ----
$HKCU.OpenSubKey($mui, $true).DeleteValue("$otherMui.FriendlyAppName", $false)
$HKCU.OpenSubKey($store, $true).DeleteValue($other, $false)
$HKCU.DeleteSubKeyTree("$tray\9990002", $false)
$HKCU.DeleteSubKeyTree("$notify\Test.KeepOther", $false)
$HKCU.OpenSubKey($ua, $true).DeleteValue((ConvertTo-Rot13 $other), $false)
$HKCU.OpenSubKey($ua, $true).DeleteValue((ConvertTo-Rot13 $otherTft), $false)
Remove-Item -LiteralPath $tftData -Recurse -Force -ErrorAction SilentlyContinue
$HKCU.OpenSubKey($run, $true).DeleteValue('KeepOtherTest', $false)
Remove-Item -LiteralPath $linkOther -Force -ErrorAction SilentlyContinue
foreach ($link in $ourDesktopLink, $ourStartLink, $enDesktopLink, $enStartLink) { Remove-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue }
Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $linkWork -Recurse -Force -ErrorAction SilentlyContinue

if ($failures.Count -gt 0) {
    Write-Host "`n卸载测试失败 $($failures.Count) 项："
    $failures | ForEach-Object { Write-Host "  $_" }
    exit 1
}
Write-Host "`n卸载测试全部通过"
