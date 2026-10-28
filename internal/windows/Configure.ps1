param([switch]$SelfTest, [ValidateSet('', 'save', 'fail', 'gpu-save')][string]$SelfTestFlow, [string]$SelfTestImagePath, [string]$SettingsPath = "$PSScriptRoot\..\..\settings.local.json")
$ErrorActionPreference = 'Stop'
$taskInternalRoot = Split-Path -Parent $PSScriptRoot
$taskProjectRoot = Split-Path -Parent $taskInternalRoot
. (Join-Path $PSScriptRoot 'windows_common.ps1')
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$taskForm = New-Object Windows.Forms.Form
$taskForm.Text = 'FR3_pipeline - 首次設定 / 環境設定'
$taskForm.Size = New-Object Drawing.Size(920, 800)
$taskForm.MinimumSize = New-Object Drawing.Size(520, 420)
$taskForm.StartPosition = 'CenterScreen'
$taskForm.Font = New-Object Drawing.Font('Microsoft JhengHei', 10)
$taskLayout = New-Object Windows.Forms.TableLayoutPanel
$taskLayout.Dock = 'Fill'
$taskLayout.ColumnCount = 1
$taskLayout.RowCount = 4
$taskLayout.ColumnStyles.Add([Windows.Forms.ColumnStyle]::new('Percent', 100)) | Out-Null
$taskLayout.RowStyles.Add([Windows.Forms.RowStyle]::new('Percent', 60)) | Out-Null
$taskLayout.RowStyles.Add([Windows.Forms.RowStyle]::new('AutoSize')) | Out-Null
$taskLayout.RowStyles.Add([Windows.Forms.RowStyle]::new('Percent', 40)) | Out-Null
$taskLayout.RowStyles.Add([Windows.Forms.RowStyle]::new('AutoSize')) | Out-Null
$taskForm.Controls.Add($taskLayout)
$taskEditor = New-Object Windows.Forms.Panel
$taskEditor.Dock = 'Fill'
$taskEditor.AutoScroll = $true
$taskLayout.Controls.Add($taskEditor, 0, 0)
$taskTabs = New-Object Windows.Forms.TabControl
$taskTabs.Dock = 'Top'
$taskTabs.Height = 450
$taskEditor.Controls.Add($taskTabs)
$taskInstallTab = New-Object Windows.Forms.TabPage
$taskInstallTab.Text = '新電腦：整合安裝'
$taskInstallTab.AutoScroll = $true
$taskExistingTab = New-Object Windows.Forms.TabPage
$taskExistingTab.Text = '已有環境：選取位置'
$taskExistingTab.AutoScroll = $true
$taskTabs.TabPages.AddRange(@($taskInstallTab, $taskExistingTab))
$taskButtons = @()
$taskRunning = $null
$taskCompletion = $null
$taskFields = @{}
$taskLastExitCode = $null
$taskSetupDir = Join-Path $taskProjectRoot 'runs\setup'
if ($SelfTestFlow) {
    if (-not $PSBoundParameters.ContainsKey('SettingsPath')) { throw 'SelfTestFlow requires an explicit isolated -SettingsPath.' }
    $taskSetupDir = Join-Path (Split-Path -Parent $SettingsPath) 'setup-test'
}
$taskCandidatePath = Join-Path $taskSetupDir 'candidate.local.json'

function Test-Fr3SavedSettings {
    if (-not (Test-Path -LiteralPath $SettingsPath)) { return $false }
    try {
        $taskValue = Get-Content -LiteralPath $SettingsPath -Raw -Encoding UTF8 | ConvertFrom-Json
        return (@(Get-Fr3SettingsErrors $taskValue $taskProjectRoot).Count -eq 0)
    } catch { return $false }
}

function Add-Fr3Label($Parent, [string]$Text, [int]$X, [int]$Y, [int]$Width = 820, [int]$Height = 30) {
    $taskLabel = New-Object Windows.Forms.Label
    $taskLabel.Text = $Text
    $taskLabel.Location = New-Object Drawing.Point($X, $Y)
    $taskLabel.Size = New-Object Drawing.Size($Width, $Height)
    $Parent.Controls.Add($taskLabel)
    return $taskLabel
}

function Add-Fr3Button($Parent, [string]$Text, [int]$X, [int]$Y, [int]$Width, [scriptblock]$Action) {
    $taskButton = New-Object Windows.Forms.Button
    $taskButton.Text = $Text
    $taskButton.Location = New-Object Drawing.Point($X, $Y)
    $taskButton.Size = New-Object Drawing.Size($Width, 34)
    $taskButton.Add_Click($Action)
    $Parent.Controls.Add($taskButton)
    $script:taskButtons += $taskButton
    return $taskButton
}

function Read-Fr3FormSettings {
    $taskResult = [ordered]@{}
    foreach ($taskKey in $taskFields.Keys) {
        $taskValue = $taskFields[$taskKey].Text.Trim()
        if ($taskValue -and -not [IO.Path]::IsPathRooted($taskValue)) { $taskValue = Join-Path (Split-Path -Parent $SettingsPath) $taskValue }
        $taskResult[$taskKey] = $taskValue
    }
    $taskResult['pem_batch_size'] = 2
    return $taskResult
}

function Set-Fr3FormSettings($Value) {
    foreach ($taskKey in $taskFields.Keys) {
        if ($Value.$taskKey) { $taskFields[$taskKey].Text = $Value.$taskKey }
    }
}

function Start-Fr3Background([string]$Executable, [string[]]$Arguments, [string]$Completion) {
    $taskLogDir = $taskSetupDir
    New-Item -ItemType Directory -Path $taskLogDir -Force | Out-Null
    $taskStamp = Get-Date -Format 'yyyyMMdd_HHmmss_ffff'
    $script:taskOutLog = Join-Path $taskLogDir "$taskStamp.stdout.log"
    $script:taskErrLog = Join-Path $taskLogDir "$taskStamp.stderr.log"
    $taskQuoted = $Arguments | ForEach-Object { '"' + $_.Replace('"', '\"') + '"' }
    $script:taskRunning = Start-Process -FilePath $Executable -ArgumentList $taskQuoted -WorkingDirectory $taskProjectRoot -WindowStyle Hidden -RedirectStandardOutput $taskOutLog -RedirectStandardError $taskErrLog -PassThru
    # Retain the handle before polling. Windows PowerShell 5.1 otherwise may
    # return a null ExitCode for an exited process created by Start-Process.
    $script:taskHeldHandle = $taskRunning.Handle
    $script:taskLastExitCode = $null
    $script:taskCompletion = $Completion
    foreach ($taskButton in $taskButtons) { $taskButton.Enabled = $false }
    $taskStatus.Text = '執行中；日誌會持續更新。請勿同時啟動其他安裝。'
    $taskTimer.Start()
}

$null = Add-Fr3Label $taskInstallTab "第一次使用：先安裝 Git、Miniconda/Anaconda、NVIDIA 驅動與 VS Build Tools 2022。`r`nVS 需勾選 C++ x64 工具、MSVC v143 14.38、Windows SDK。下方可開啟官方說明。" 16 15 840 68
$taskLinks = @(
    @('Conda', 'https://docs.conda.io/projects/conda/en/stable/user-guide/install/windows.html'),
    @('Git', 'https://git-scm.com/downloads/win'),
    @('NVIDIA 驅動', 'https://www.nvidia.com/Download/index.aspx'),
    @('VS Build Tools', 'https://learn.microsoft.com/en-us/visualstudio/install/workload-component-id-vs-build-tools?view=vs-2022')
)
for ($taskIndex = 0; $taskIndex -lt $taskLinks.Count; $taskIndex++) {
    $taskUrl = $taskLinks[$taskIndex][1]
    $taskAction = { Start-Process $taskUrl }.GetNewClosure()
    $null = Add-Fr3Button $taskInstallTab $taskLinks[$taskIndex][0] (16 + $taskIndex * 160) 88 150 $taskAction
}
$null = Add-Fr3Label $taskInstallTab '安裝目錄（模型、獨立環境、Blender）：' 16 143
$taskRuntime = New-Object Windows.Forms.TextBox
$taskRuntime.Text = Join-Path $env:LOCALAPPDATA 'FR3_pipeline\runtime'
$taskRuntime.Location = New-Object Drawing.Point(16, 173)
$taskRuntime.Width = 720
$taskInstallTab.Controls.Add($taskRuntime)
$null = Add-Fr3Button $taskInstallTab '選目錄' 747 168 100 {
    $taskDialog = New-Object Windows.Forms.FolderBrowserDialog
    if ($taskDialog.ShowDialog() -eq 'OK') { $taskRuntime.Text = $taskDialog.SelectedPath }
}
$null = Add-Fr3Label $taskInstallTab 'Conda 執行檔（自動偵測，可更換）：' 16 218
$taskConda = New-Object Windows.Forms.TextBox
$taskConda.Text = Find-Fr3Conda
$taskConda.Location = New-Object Drawing.Point(16, 248)
$taskConda.Width = 720
$taskInstallTab.Controls.Add($taskConda)
$null = Add-Fr3Button $taskInstallTab '選檔案' 747 243 100 {
    $taskDialog = New-Object Windows.Forms.OpenFileDialog
    $taskDialog.Filter = 'Conda (conda.exe)|conda.exe'
    if ($taskDialog.ShowDialog() -eq 'OK') { $taskConda.Text = $taskDialog.FileName }
}
$null = Add-Fr3Label $taskInstallTab "整合安裝依序準備 SAM6D、CUDA 編譯套件、Trellis、權重與 Blender，最後測試 GPU。`r`n第一次需要多 GB 下載，可能花較長時間；日常操作不會重裝。系統前置軟體需先完成安裝。" 16 298 840 58
$null = Add-Fr3Button $taskInstallTab '檢查前置條件' 16 365 190 {
    Start-Fr3Background 'powershell.exe' @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'Install_Pipeline.ps1'), '-RuntimeRoot', $taskRuntime.Text.TrimEnd('\'), '-CondaExe', $taskConda.Text, '-CheckOnly') 'check'
}
$null = Add-Fr3Button $taskInstallTab '安裝整套環境' 226 365 190 {
    Start-Fr3Background 'powershell.exe' @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'Install_Pipeline.ps1'), '-RuntimeRoot', $taskRuntime.Text.TrimEnd('\'), '-CondaExe', $taskConda.Text, '-SettingsPath', $SettingsPath) 'install'
}

$null = Add-Fr3Label $taskExistingTab '選取已安裝的環境位置。這些位置只儲存在本機，不需要編輯 Python 或 JSON。' 16 15 840 45
$taskDefinitions = @(
    @('sam6d_python', 'SAM6D 的 python.exe', 'file'),
    @('sam6d_root', 'SAM6D 程式目錄（含 Instance_Segmentation_Model）', 'folder'),
    @('trellis_python', 'Trellis 的 python.exe', 'file'),
    @('trellis_root', 'Trellis 模型根目錄（含 trellis_weights.json）', 'folder'),
    @('blender', 'Blender 3.3.1 的 blender.exe', 'file')
)
for ($taskIndex = 0; $taskIndex -lt $taskDefinitions.Count; $taskIndex++) {
    $taskDefinition = $taskDefinitions[$taskIndex]
    $taskKey = $taskDefinition[0]
    $null = Add-Fr3Label $taskExistingTab $taskDefinition[1] 16 (60 + $taskIndex * 57) 730 23
    $taskField = New-Object Windows.Forms.TextBox
    $taskField.Location = New-Object Drawing.Point(16, (83 + $taskIndex * 57))
    $taskField.Width = 720
    $taskExistingTab.Controls.Add($taskField)
    $taskFields[$taskKey] = $taskField
    $taskKind = $taskDefinition[2]
    $taskAction = {
        if ($taskKind -eq 'folder') { $taskDialog = New-Object Windows.Forms.FolderBrowserDialog } else { $taskDialog = New-Object Windows.Forms.OpenFileDialog; $taskDialog.Filter = 'Executable|*.exe' }
        if ($taskDialog.ShowDialog() -eq 'OK') { $taskFields[$taskKey].Text = if ($taskKind -eq 'folder') { $taskDialog.SelectedPath } else { $taskDialog.FileName } }
    }.GetNewClosure()
    $null = Add-Fr3Button $taskExistingTab '選擇' 747 (78 + $taskIndex * 57) 100 $taskAction
}
$null = Add-Fr3Button $taskExistingTab '偵測常見安裝位置' 16 372 190 {
    $taskDefaults = Get-Fr3DefaultSettings $taskRuntime.Text
    Set-Fr3FormSettings $taskDefaults
    foreach ($taskLegacy in @((Join-Path $env:USERPROFILE 'Desktop\SAM6D\SAM6D_Isaac_Test'), (Join-Path $env:USERPROFILE 'Desktop\SAM6D_Isaac_Test'))) {
        if (Test-Path -LiteralPath (Join-Path $taskLegacy 'SAM-6D\SAM-6D')) {
            $taskFields['sam6d_root'].Text = Join-Path $taskLegacy 'SAM-6D\SAM-6D'
            $taskFields['sam6d_python'].Text = Join-Path $env:USERPROFILE 'anaconda3\envs\sam6d\python.exe'
            $taskFields['blender'].Text = Join-Path $taskLegacy 'tools\blender-3.3.1-windows-x64\blender.exe'
            break
        }
    }
    $taskLegacyTrellis = Join-Path $env:USERPROFILE 'Documents\TRELLIS_Windows'
    if (Test-Path -LiteralPath (Join-Path $taskLegacyTrellis 'trellis_weights.json')) {
        $taskFields['trellis_root'].Text = $taskLegacyTrellis
        $taskFields['trellis_python'].Text = Join-Path $taskLegacyTrellis 'env\python.exe'
    }
}
$null = Add-Fr3Button $taskExistingTab 'GPU 檢查、儲存並完成' 226 372 240 {
    $taskCandidateSettings = Read-Fr3FormSettings
    $taskProblems = @(Get-Fr3SettingsErrors $taskCandidateSettings $taskProjectRoot)
    if ($taskProblems.Count) { $taskLog.Text = $taskProblems -join "`r`n"; return }
    $taskCandidate = $taskCandidatePath
    Save-Fr3Settings $taskCandidateSettings $taskCandidate
    Start-Fr3Background $taskCandidateSettings.sam6d_python @('-u', (Join-Path $taskInternalRoot 'scripts\doctor.py'), '--settings', $taskCandidate) 'save'
}
$taskStatus = Add-Fr3Label $taskLayout '新電腦先安裝前置軟體；已有環境可直接切換至「已有環境」頁籤。' 0 0 865 36
$taskLayout.SetCellPosition($taskStatus, [Windows.Forms.TableLayoutPanelCellPosition]::new(0, 1))
$taskStatus.Dock = 'Fill'
$taskStatus.AutoSize = $true
$taskStatus.Padding = New-Object Windows.Forms.Padding(8)
$taskLog = New-Object Windows.Forms.TextBox
$taskLog.Multiline = $true
$taskLog.ReadOnly = $true
$taskLog.ScrollBars = 'Both'
$taskLog.WordWrap = $false
$taskLog.Location = New-Object Drawing.Point(16, 492)
$taskLog.Size = New-Object Drawing.Size(865, 207)
$taskLog.Font = New-Object Drawing.Font('Consolas', 9)
$taskLog.Dock = 'Fill'
$taskLayout.Controls.Add($taskLog, 0, 2)
$taskFooter = New-Object Windows.Forms.FlowLayoutPanel
$taskFooter.Dock = 'Fill'
$taskFooter.AutoSize = $true
$taskFooter.AutoSizeMode = 'GrowAndShrink'
$taskFooter.FlowDirection = 'RightToLeft'
$taskFooter.WrapContents = $true
$taskFooter.Padding = New-Object Windows.Forms.Padding(8)
$taskLayout.Controls.Add($taskFooter, 0, 3)
$taskFinishButton = Add-Fr3Button $taskFooter '完成設定' 0 0 210 {
    if (-not (Test-Path -LiteralPath $SettingsPath)) { $taskStatus.Text = '請先完成安裝，或在已有環境頁進行 GPU 檢查並儲存。'; return }
    $taskSaved = Get-Content -LiteralPath $SettingsPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $taskProblems = @(Get-Fr3SettingsErrors $taskSaved $taskProjectRoot)
    if ($taskProblems.Count) { $taskLog.Text = $taskProblems -join "`r`n"; $taskStatus.Text = '設定中的位置仍不完整，請修正後儲存。'; return }
    $taskForm.DialogResult = 'OK'
    $taskForm.Close()
}
$null = Add-Fr3Button $taskFooter '開啟新手指南' 0 0 170 { Start-Process (Join-Path $taskProjectRoot 'docs\QUICKSTART.md') }
$taskForm.AcceptButton = $taskFinishButton
$taskFinishButton.Enabled = Test-Fr3SavedSettings
$taskTimer = New-Object Windows.Forms.Timer
$taskTimer.Interval = 500
$taskTimer.Add_Tick({
    try {
    $taskContent = ''
    foreach ($taskPath in @($taskOutLog, $taskErrLog)) {
        if (Test-Path -LiteralPath $taskPath) { $taskContent += (Get-Content -LiteralPath $taskPath -Raw -Encoding UTF8) + "`r`n" }
    }
    if ($taskContent.Length -gt 40000) { $taskContent = $taskContent.Substring($taskContent.Length - 40000) }
    $taskLog.Text = $taskContent
    $taskLog.SelectionStart = $taskLog.TextLength
    $taskLog.ScrollToCaret()
    if ($taskRunning.HasExited) {
        $taskRunning.WaitForExit()
        $taskExitCode = $taskRunning.ExitCode
        $script:taskLastExitCode = $taskExitCode
        $taskTimer.Stop()
        $taskRunning.Dispose()
        $script:taskRunning = $null
        foreach ($taskButton in $taskButtons) { $taskButton.Enabled = $true }
        $taskFinishButton.Enabled = Test-Fr3SavedSettings
        if ($null -eq $taskExitCode) { throw '無法取得背景程式退出碼，設定尚未儲存。請重新開啟最新版設定工具。' }
        if ($taskExitCode -ne 0) { $taskStatus.Text = "未完成（退出碼 $taskExitCode）；請依日誌修正環境後重試。先前的設定保留。"; return }
        if ($taskCompletion -eq 'save') {
            Save-Fr3Settings (Get-Content -LiteralPath $taskCandidatePath -Raw -Encoding UTF8 | ConvertFrom-Json) $SettingsPath
        }
        if ($taskCompletion -in @('install', 'save')) {
            Set-Fr3FormSettings (Get-Content -LiteralPath $SettingsPath -Raw -Encoding UTF8 | ConvertFrom-Json)
            $taskFinishButton.Enabled = Test-Fr3SavedSettings
            $taskStatus.Text = '環境已通過 GPU 檢查並儲存。按「完成設定」即可返回。'
        } else { $taskStatus.Text = '檢查完成；prerequisites 中的 false 表示仍需安裝的系統軟體。' }
    }
    } catch {
        $taskTimer.Stop()
        $script:taskLastExitCode = 1
        if ($taskRunning -and $taskRunning.HasExited) { $taskRunning.Dispose(); $script:taskRunning = $null }
        foreach ($taskButton in $taskButtons) { $taskButton.Enabled = $true }
        $taskFinishButton.Enabled = Test-Fr3SavedSettings
        $taskStatus.Text = '無法完成設定：' + $_.Exception.Message
        $taskLog.AppendText("`r`nSETUP ERROR: " + $_.Exception.ToString())
    }
})
$taskForm.Add_FormClosing({
    param($Sender, $EventArgs)
    if ($taskRunning) { $EventArgs.Cancel = $true; $taskStatus.Text = '工作仍在執行，請等待完成後關閉。' }
})
$taskForm.Add_Shown({
    # Font/DPI scaling can enlarge the form beyond the screen. Keep its footer
    # on-screen; the editor and log independently scroll inside the remaining space.
    $taskArea = [Windows.Forms.Screen]::FromControl($taskForm).WorkingArea
    $taskWidth = [Math]::Min($taskForm.Width, $taskArea.Width - 16)
    $taskHeight = [Math]::Min($taskForm.Height, $taskArea.Height - 16)
    $taskForm.MinimumSize = New-Object Drawing.Size([Math]::Min(520, $taskWidth), [Math]::Min(420, $taskHeight))
    $taskForm.Size = New-Object Drawing.Size($taskWidth, $taskHeight)
    $taskForm.Location = New-Object Drawing.Point(($taskArea.Left + [int](($taskArea.Width - $taskWidth) / 2)), ($taskArea.Top + [int](($taskArea.Height - $taskHeight) / 2)))
})
if (Test-Path -LiteralPath $SettingsPath) {
    Set-Fr3FormSettings (Get-Content -LiteralPath $SettingsPath -Raw -Encoding UTF8 | ConvertFrom-Json)
    $taskTabs.SelectedTab = $taskExistingTab
}
if ($SelfTest) {
    $taskForm.Show()
    [Windows.Forms.Application]::DoEvents()
    $taskForm.MinimumSize = New-Object Drawing.Size(0, 0)
    $taskLayouts = @()
    foreach ($taskScale in @(1.0, 1.5)) {
        if ($taskScale -ne 1.0) { $taskForm.Scale([Drawing.SizeF]::new($taskScale, $taskScale)) }
        foreach ($taskSize in @(@(900, 1000), @(900, 760), @(900, 540), @(640, 480))) {
            $taskForm.ClientSize = New-Object Drawing.Size($taskSize[0], $taskSize[1])
            $taskForm.PerformLayout()
            $taskLayout.PerformLayout()
            $taskFooter.PerformLayout()
            $taskBounds = $taskForm.RectangleToClient($taskFinishButton.RectangleToScreen($taskFinishButton.ClientRectangle))
            if (-not $taskForm.ClientRectangle.Contains($taskBounds)) { throw "Finish is outside the client area: $taskSize / $taskScale / $taskBounds" }
            $taskFooterBounds = $taskForm.RectangleToClient($taskFooter.RectangleToScreen($taskFooter.ClientRectangle))
            $taskLogBounds = $taskForm.RectangleToClient($taskLog.RectangleToScreen($taskLog.ClientRectangle))
            if ($taskLogBounds.Bottom -gt $taskFooterBounds.Top) { throw 'Log overlaps the footer.' }
            $taskLayouts += [ordered]@{ width = $taskSize[0]; height = $taskSize[1]; scale = $taskScale; finish_visible = $true }
        }
    }
    if ($SelfTestImagePath) {
        $taskBitmap = New-Object Drawing.Bitmap($taskForm.Width, $taskForm.Height)
        $taskForm.DrawToBitmap($taskBitmap, [Drawing.Rectangle]::new(0, 0, $taskForm.Width, $taskForm.Height))
        $taskBitmap.Save($SelfTestImagePath, [Drawing.Imaging.ImageFormat]::Png)
        $taskBitmap.Dispose()
    }
    [ordered]@{ fields = $taskFields.Count; pages = $taskTabs.TabCount; buttons = $taskButtons.Count; saved_settings_changed = $false; layouts = $taskLayouts } | ConvertTo-Json -Depth 4
    $taskForm.Dispose()
    return
}
if ($SelfTestFlow) {
    # Exercise the real child-process/timer/save/Finish lifecycle under WinPS 5.1.
    $taskFlowTimer = New-Object Windows.Forms.Timer
    $taskFlowTimer.Interval = 100
    $taskFlowDeadline = [DateTime]::UtcNow.AddSeconds(90)
    $taskFlowError = $null
    $taskFlowFinished = $false
    $taskFlowOriginal = if (Test-Path -LiteralPath $SettingsPath) { [IO.File]::ReadAllText($SettingsPath) } else { $null }
    $taskForm.Add_Shown({
        if (-not (Test-Path -LiteralPath $taskCandidatePath)) { throw 'Test fixture candidate is missing.' }
        if ($SelfTestFlow -eq 'gpu-save') {
            $taskFixture = Get-Content -LiteralPath $taskCandidatePath -Raw -Encoding UTF8 | ConvertFrom-Json
            Start-Fr3Background $taskFixture.sam6d_python @('-u', (Join-Path $taskInternalRoot 'scripts\doctor.py'), '--settings', $taskCandidatePath) 'save'
        } else {
            $taskCode = if ($SelfTestFlow -eq 'fail') { 17 } else { 0 }
            Start-Fr3Background 'powershell.exe' @('-NoProfile', '-Command', "Start-Sleep -Milliseconds 150; exit $taskCode") 'save'
        }
        $taskFlowTimer.Start()
    })
    $taskFlowTimer.Add_Tick({
        if ([DateTime]::UtcNow -gt $taskFlowDeadline) { $script:taskFlowError = 'Setup completion timed out.' }
        elseif ($taskRunning) { return }
        elseif ($SelfTestFlow -eq 'fail') {
            $taskNow = if (Test-Path -LiteralPath $SettingsPath) { [IO.File]::ReadAllText($SettingsPath) } else { $null }
            if ($taskLastExitCode -ne 17 -or $taskNow -cne $taskFlowOriginal) { $script:taskFlowError = 'Failed check replaced settings or lost exit code.' }
            else { $script:taskFlowFinished = $true }
        } elseif ($taskLastExitCode -ne 0 -or -not (Test-Fr3SavedSettings) -or -not $taskFinishButton.Enabled) {
            $script:taskFlowError = 'Successful check did not save settings and enable Finish: ' + $taskStatus.Text
        } else {
            $script:taskFlowFinished = $true
            $taskFinishButton.PerformClick()
        }
        $taskFlowTimer.Stop()
        if ($taskRunning) { $taskRunning.Kill(); $taskRunning.WaitForExit(); $script:taskRunning = $null }
        if ($taskForm.Visible) { $taskForm.Close() }
    })
}
$taskResult = $taskForm.ShowDialog()
$taskForm.Dispose()
if ($SelfTestFlow) {
    $taskFlowTimer.Dispose()
    if ($taskFlowError -or -not $taskFlowFinished) { throw "Setup flow failed: $taskFlowError" }
    if ($SelfTestFlow -ne 'fail' -and $taskResult -ne 'OK') { throw 'Finish did not close the dialog with OK.' }
    [ordered]@{ flow = $SelfTestFlow; exit_code = $taskLastExitCode; settings_saved = (Test-Fr3SavedSettings); finish_clicked = ($taskResult -eq 'OK') } | ConvertTo-Json
    return
}
if ($taskResult -ne 'OK') { exit 2 }
exit 0
