# Passive by default. The optional -Open switch is only for a user-initiated refresh.
param([switch]$Open,[string]$Only='')
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$all=[System.Windows.Automation.TreeScope]::Descendants
$button=[System.Windows.Automation.ControlType]::Button
$buttonFilter=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty,$button)
$windowsFilter=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::Window)
$everything=[System.Windows.Automation.Condition]::TrueCondition
if($Open){
 Add-Type -AssemblyName System.Windows.Forms
 Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class PulseUI {
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hwnd);
 [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hwnd);
 [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hwnd,int command);
}
'@
}
function Find-UsageButton($pane){
  $pane.FindAll($all,$buttonFilter)|Where-Object {$_.Current.Name -match '^Usage( (&|and) billing)?$' -and !$_.Current.IsOffscreen}|Select-Object -First 1
}
function Get-QuotaWindow($root,$slot){
  if($slot -eq 'x'){
    if((Find-UsageButton $root) -and ($root.FindAll($all,$buttonFilter)|Where-Object {$_.Current.Name -eq 'General'})){return $root}
  }else{
    $root.FindAll($all,$windowsFilter)|Where-Object {$_.Current.Name -eq 'Settings'}|Select-Object -First 1
  }
}
function Read-VisibleUsage($modal,$slot){
 $result=@{}
 if(!$modal){return $result}
 $resetText=''
 foreach($elem in $modal.FindAll($all,$everything)){
   $v=$elem.Current
   $name=$v.Name.Trim()
   if($slot -eq 'x'){
     if($name -match '^Weekly usage:\s*(\d{1,3}(?:\.\d+)?)\s*%\s*used$'){
       $result.weekly=@{used=[math]::Round([double]$Matches[1]);reset=''}
       break
     }
   }else{
     if($name -match '^Resets? (?:[a-z]{3,9} )?\d{1,2}:\d{2} [AP]M$'){$resetText=$name}
     if($v.ControlType -ne [System.Windows.Automation.ControlType]::ProgressBar){continue}
     $key=if($name -eq 'Current session'){'session'}elseif($name -in @('This week','Current week','All models')){'weekly'}else{''}
     $pattern=$null
     if($key -and $elem.TryGetCurrentPattern([System.Windows.Automation.RangeValuePattern]::Pattern,[ref]$pattern)){
       $range=$pattern.Current
       if($range.Minimum -eq 0 -and $range.Maximum -eq 100 -and $range.Value -ge 0 -and $range.Value -le 100){
         $result[$key]=@{used=[math]::Round($range.Value);reset=$resetText}
       }
     }
     $resetText=''
   }
 }
 return $result
}
$accounts=@{}
$procs=@(Get-Process -Name 'Claude','Grok Bot' -ErrorAction SilentlyContinue|Where-Object MainWindowHandle -ne 0)
foreach($proc in $procs){
 $isGrok=$proc.ProcessName -eq 'Grok Bot'
 if($Only -eq 'x' -and !$isGrok){continue}
 if($isGrok){$slot='x'}else{
  $flags=(Get-CimInstance Win32_Process -Filter "ProcessId=$($proc.Id)").CommandLine
  if(!$flags){continue}
  $slot=if($flags -match 'Claude-Second'){'claude2'}elseif($flags -notmatch 'user-data-dir'){'claude1'}else{'unknown'}
 }
 if($slot -eq 'unknown' -or ($Only -and $Only -ne $slot)){continue}
 $handle=$proc.MainWindowHandle
 $opened=$false
 $minimized=$false
 try{
  $root=[System.Windows.Automation.AutomationElement]::FromHandle($handle)
  $pane=Get-QuotaWindow $root $slot
  $data=Read-VisibleUsage $pane $slot
  if($Open){
   $original=[PulseUI]::GetForegroundWindow()
   $minimized=[PulseUI]::IsIconic($handle)
   if(!$pane){
    if($minimized){[void][PulseUI]::ShowWindow($handle,9)}
    [void][PulseUI]::SetForegroundWindow($handle)
    Start-Sleep -Milliseconds 550
    if([PulseUI]::GetForegroundWindow() -ne $handle){continue}
    [System.Windows.Forms.SendKeys]::SendWait('^,')
    for($j=0;$j -lt 10 -and !$pane;$j++){
      Start-Sleep -Milliseconds 500
      $pane=Get-QuotaWindow $root $slot
    }
    $opened=[bool]$pane
   }
   if($pane -and !$data.Count){
     $item=Find-UsageButton $pane
     $invoke=$null
     if($item -and $item.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$invoke)){
       $invoke.Invoke()
       for($j=0;$j -lt 6;$j++){
         Start-Sleep -Milliseconds 900
         $data=Read-VisibleUsage (Get-QuotaWindow $root $slot) $slot
         if($data.weekly){break}
       }
     }
   }
  }
  if($data.Count){$accounts[$slot]=$data}
 } catch {continue}
 finally{
  if($Open -and $opened -and [PulseUI]::GetForegroundWindow() -eq $handle){
    [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
    Start-Sleep -Milliseconds 150
    if([PulseUI]::GetForegroundWindow() -eq $handle -and $original -ne $handle){[void][PulseUI]::SetForegroundWindow($original)}
  }
  if($minimized){[void][PulseUI]::ShowWindow($handle,6)}
 }
}
$accounts|ConvertTo-Json -Depth 5 -Compress
