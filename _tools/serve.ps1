# SIDERA local static server (PowerShell 5.1 fallback, no admin required).
# Only binds 127.0.0.1. Exists because browsers only expose getUserMedia
# and dynamic module imports in a secure context (http://127.0.0.1 counts).
param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$root = [System.IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))

$mime = @{
  '.html'='text/html; charset=utf-8'; '.js'='text/javascript; charset=utf-8';
  '.mjs'='text/javascript; charset=utf-8'; '.css'='text/css; charset=utf-8';
  '.json'='application/json; charset=utf-8'; '.wasm'='application/wasm';
  '.task'='application/octet-stream'; '.png'='image/png'; '.jpg'='image/jpeg';
  '.svg'='image/svg+xml'; '.ico'='image/x-icon'; '.woff2'='font/woff2'
}

$listener = $null
$port = 0
foreach ($p in 8765..8825) {
  try {
    $l = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $p)
    $l.Start()
    $listener = $l; $port = $p; break
  } catch { }
}
if (-not $listener) { Write-Host 'No free port in 8765-8825.'; exit 1 }

$url = 'http://127.0.0.1:' + $port + '/index.html'
Write-Host ('SIDERA is serving at ' + $url)
Write-Host 'Camera gestures work on this address. Close this window to stop.'
if (-not $NoBrowser) { Start-Process $url }

$allowedHosts = @(('127.0.0.1:' + $port), ('localhost:' + $port))
$enc = [System.Text.Encoding]::ASCII
try {
  while ($true) {
    $client = $listener.AcceptTcpClient()
    try {
      $stream = $client.GetStream()
      $reader = New-Object System.IO.StreamReader($stream, $enc)
      $line = $reader.ReadLine()
      if ($line) {
        $parts = $line.Split(' ')
        $raw = if ($parts.Length -gt 1) { $parts[1] } else { '/' }
        $hostHdr = ''
        # 读完整个请求头，同时取出 Host 用于防 DNS rebinding
        while ($true) {
          $h = $reader.ReadLine()
          if ($h -eq $null -or $h -eq '') { break }
          if ($h -match '^(?i)Host:\s*(.+)$') { $hostHdr = $Matches[1].Trim() }
        }
        $rel = [System.Uri]::UnescapeDataString(($raw.Split('?')[0]).TrimStart('/'))
        if ($rel -eq '') { $rel = 'index.html' }
        $full = [System.IO.Path]::GetFullPath((Join-Path $root $rel))
        $status = '200 OK'
        $type = 'application/octet-stream'
        $body = $null
        $rootPrefix = $root + [System.IO.Path]::DirectorySeparatorChar
        if ($allowedHosts -notcontains $hostHdr.ToLower()) {
          $status = '403 Forbidden'
        } elseif (-not $full.StartsWith($rootPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
          $status = '403 Forbidden'
        } elseif (Test-Path -LiteralPath $full -PathType Leaf) {
          $ext = [System.IO.Path]::GetExtension($full).ToLower()
          if ($mime.ContainsKey($ext)) { $type = $mime[$ext] }
          $body = [System.IO.File]::ReadAllBytes($full)
        } else {
          $status = '404 Not Found'
        }
        $head = 'HTTP/1.1 ' + $status + "`r`n" +
                'Content-Type: ' + $type + "`r`n" +
                'Cache-Control: no-store' + "`r`n" +
                'X-Content-Type-Options: nosniff' + "`r`n" +
                'X-Frame-Options: DENY' + "`r`n" +
                'Cross-Origin-Resource-Policy: same-origin' + "`r`n" +
                'Referrer-Policy: no-referrer' + "`r`n" +
                'Connection: close' + "`r`n" +
                'Content-Length: ' + $(if ($body) { $body.Length } else { 0 }) + "`r`n`r`n"
        $hb = $enc.GetBytes($head)
        $stream.Write($hb, 0, $hb.Length)
        if ($body) { $stream.Write($body, 0, $body.Length) }
        $stream.Flush()
      }
    } catch { }
    finally { $client.Close() }
  }
} finally {
  $listener.Stop()
}
