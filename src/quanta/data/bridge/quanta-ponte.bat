@echo off
rem Ponte do Quanta: manda para o Quanta cada arquivo novo da pasta onde este programa esta.
rem So le e envia: nao apaga, nao move e nao renomeia nada. A chave de envio esta aqui dentro: nao passe este arquivo adiante.
title Ponte do Quanta
set "QUANTA_PONTE=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:QUANTA_PONTE); Invoke-Expression $t.Substring($t.IndexOf('##'+'PONTE'))"
pause
exit /b
##PONTE (PowerShell 2 or newer: comes with Windows 7 and later)
$ErrorActionPreference = 'Stop'
$server = '@SERVER@'; $token = '@TOKEN@'; $pin = '@PIN@'
$dir = [IO.Path]::GetDirectoryName($env:QUANTA_PONTE)
$utf8 = New-Object Text.UTF8Encoding($false)
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]3072 } catch { }
if ($pin) { # certificate made by the Quanta server itself: accept that one and no other
  Add-Type -TypeDefinition @'
public static class QuantaPin {
  public static string Pin;
  public static bool Check(object s, System.Security.Cryptography.X509Certificates.X509Certificate c, System.Security.Cryptography.X509Certificates.X509Chain h, System.Net.Security.SslPolicyErrors e) {
    if (e == System.Net.Security.SslPolicyErrors.None) return true;
    if (c == null) return false;
    using (System.Security.Cryptography.SHA256 a = System.Security.Cryptography.SHA256.Create())
      return System.BitConverter.ToString(a.ComputeHash(c.GetRawCertData())).Replace("-", "") == Pin;
  }
  public static void On(string pin) { Pin = pin; System.Net.ServicePointManager.ServerCertificateValidationCallback = Check; }
}
'@
  [QuantaPin]::On($pin)
}
function Say($text) { Write-Host ((Get-Date -Format 'HH:mm:ss') + ' ' + $text) }
function Unix($d) { [long][Math]::Floor(($d - (New-Object DateTime 1970, 1, 1)).TotalSeconds) }
function Post($what, $body) {
  $w = New-Object Net.WebClient
  try {
    $w.Headers.Add('Authorization', "Bearer $token")
    $w.Headers.Add('Content-Type', 'application/octet-stream')
    return $utf8.GetString($w.UploadData("$server/api/bridge/$what", 'POST', $body))
  } finally { $w.Dispose() }
}
function Look {
  $lines = New-Object Text.StringBuilder
  Get-ChildItem -LiteralPath $dir -Recurse -ErrorAction SilentlyContinue | Where-Object { -not $_.PSIsContainer } | ForEach-Object {
    $rel = $_.FullName.Substring($dir.Length).TrimStart('\', '/').Replace('\', '/')
    [void]$lines.Append("$($_.Length)`t$(Unix $_.LastWriteTimeUtc)`t$rel`n")
  }
  $wanted = Post "check?now=$(Unix ([DateTime]::UtcNow))" $utf8.GetBytes($lines.ToString())
  foreach ($rel in $wanted.Split("`n")) {
    if (-not $rel) { continue }
    try { # shared: never gets in the way of the program of the instrument
      $f = New-Object IO.FileStream([IO.Path]::Combine($dir, $rel), [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
    } catch { continue }
    try {
      $raw = New-Object byte[] $f.Length
      $n = 0
      while ($n -lt $raw.Length) { $k = $f.Read($raw, $n, $raw.Length - $n); if ($k -le 0) { break }; $n += $k }
    } finally { $f.Dispose() }
    if ((Post ('file?path=' + [Uri]::EscapeDataString($rel)) $raw) -eq 'ok') { Say "enviado: $rel" }
  }
}
Say "Ponte do Quanta ligada. Pasta: $dir"
Say 'Deixe esta janela aberta (pode minimizar). Para parar, feche-a.'
$fine = ''
while ($true) {
  try {
    Look
    if ($fine -ne 'yes') { Say "conectado a $server" }
    $fine = 'yes'
  } catch {
    $e = $_.Exception
    while ($e.InnerException -and -not ($e -is [Net.WebException])) { $e = $e.InnerException }
    $code = 0
    if (($e -is [Net.WebException]) -and $e.Response) { $code = [int]$e.Response.StatusCode }
    if ($code -eq 401) { Say 'Esta ponte foi desligada no Quanta. Baixe uma nova na pagina Pastas vigiadas.'; break }
    if ($fine -ne 'no') { Say "sem conexao com $server ($($e.Message)); tentando de novo sozinho" }
    $fine = 'no'
  }
  Start-Sleep -Seconds 10
}
