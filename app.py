#!/usr/bin/env python3
import subprocess
import psutil
import os
import time
import signal
from flask import Flask, jsonify, render_template_string, request
from setproctitle import setproctitle
setproctitle('rpi-monitor')

app = Flask(__name__)

HTML = '''<!DOCTYPE html>
<html lang="pt">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>RPi Monitor</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700&family=Inter:wght@300;400;600&display=swap');

  :root {
    --bg:      #0d1117;
    --surface: #161b22;
    --border:  #21262d;
    --accent:  #58a6ff;
    --green:   #3fb950;
    --yellow:  #d29922;
    --red:     #f85149;
    --muted:   #8b949e;
    --text:    #e6edf3;
  }

  * { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    background: var(--bg);
    color: var(--text);
    font-family: Inter, sans-serif;
    min-height: 100vh;
    padding: 24px 16px;
  }

  header {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 32px;
  }
  .logo {
    width: 36px; height: 36px;
    background: linear-gradient(135deg, var(--accent), #a371f7);
    border-radius: 10px;
    display: grid; place-items: center;
    font-size: 18px;
  }
  h1 { font-size: 1.2rem; font-weight: 600; }
  .subtitle { font-size: .8rem; color: var(--muted); margin-top: 2px; }
  .pulse {
    margin-left: auto;
    display: flex; align-items: center; gap: 6px;
    font-size: .75rem; color: var(--muted);
  }
  .pulse-dot {
    width: 7px; height: 7px; border-radius: 50%;
    background: var(--green);
    animation: pulse 2s ease-in-out infinite;
  }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.3} }

  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 16px;
    margin-bottom: 24px;
  }
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
  }
  .card-label {
    font-size: .7rem; font-weight: 600;
    letter-spacing: .12em; text-transform: uppercase;
    color: var(--muted); margin-bottom: 12px;
  }
  .card-value {
    font-family: "JetBrains Mono", monospace;
    font-size: 2.2rem; font-weight: 700;
    line-height: 1; margin-bottom: 10px;
  }
  .bar-wrap { background: var(--border); border-radius: 4px; height: 6px; overflow: hidden; }
  .bar { height: 100%; border-radius: 4px; transition: width .5s ease, background .5s ease; }
  .bar-meta {
    display: flex; justify-content: space-between;
    font-size: .72rem; color: var(--muted); margin-top: 6px;
  }

  .temp-grid { display: flex; gap: 16px; flex-wrap: wrap; }
  .temp-item { flex: 1; min-width: 80px; }
  .temp-label { font-size: .65rem; color: var(--muted); margin-bottom: 4px; }
  .temp-val { font-family: "JetBrains Mono", monospace; font-size: 1.4rem; font-weight: 700; }

  .disk-table { width: 100%; border-collapse: collapse; font-size: .8rem; }
  .disk-table th {
    text-align: left; color: var(--muted);
    font-size: .68rem; font-weight: 600;
    letter-spacing: .06em; text-transform: uppercase;
    padding-bottom: 8px;
  }
  .disk-table td { padding: 5px 0; vertical-align: middle; }
  .mini-bar-wrap { background: var(--border); border-radius: 3px; height: 4px; width: 80px; overflow: hidden; }
  .mini-bar { height: 100%; border-radius: 3px; transition: width .5s ease; }

  .net-row { display: flex; justify-content: space-between; margin-bottom: 8px; font-size: .82rem; }
  .net-label { color: var(--muted); }
  .net-val { font-family: "JetBrains Mono", monospace; }

  /* task manager */
  .tm-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px; }
  .tm-search {
    background: var(--bg); border: 1px solid var(--border);
    border-radius: 8px; padding: 5px 10px;
    color: var(--text); font-size: .8rem; width: 180px; outline: none;
  }
  .tm-search:focus { border-color: var(--accent); }
  .tm-tabs { display: flex; gap: 6px; margin-bottom: 14px; }
  .tm-tab {
    background: none; border: 1px solid var(--border);
    border-radius: 6px; color: var(--muted);
    font-size: .72rem; font-weight: 600;
    padding: 4px 12px; cursor: pointer; transition: all .2s;
  }
  .tm-tab.active { background: var(--accent); border-color: var(--accent); color: #fff; }
  .proc-table { width: 100%; border-collapse: collapse; font-size: .78rem; }
  .proc-table th {
    text-align: left; color: var(--muted);
    font-size: .66rem; font-weight: 600;
    letter-spacing: .06em; text-transform: uppercase;
    padding-bottom: 8px;
  }
  .proc-table td { padding: 5px 4px; vertical-align: middle; border-top: 1px solid #1a1f26; }
  .proc-table tr:hover td { background: #1a1f26; }
  .kill-btn {
    background: none; border: 1px solid var(--border);
    border-radius: 5px; color: var(--muted);
    font-size: .68rem; padding: 2px 7px;
    cursor: pointer; transition: all .15s; margin-left: 3px;
  }
  .kill-btn:hover { border-color: var(--yellow); color: var(--yellow); }
  .kill-btn.force:hover { border-color: var(--red); color: var(--red); }
  .tm-notice { font-size: .72rem; color: var(--muted); margin-top: 10px; text-align: right; }

  /* actions */
  .actions-title {
    font-size: .7rem; font-weight: 600;
    letter-spacing: .12em; text-transform: uppercase;
    color: var(--muted); margin-bottom: 14px;
  }
  .actions-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 10px;
  }
  .action-btn {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 10px; padding: 14px 16px;
    cursor: pointer; text-align: left;
    transition: border-color .2s, background .2s;
    display: flex; align-items: flex-start; gap: 12px;
  }
  .action-btn:hover { border-color: var(--accent); background: #1c2230; }
  .action-btn:disabled { opacity: .45; cursor: not-allowed; }
  .action-icon { font-size: 1.3rem; flex-shrink: 0; margin-top: 1px; }
  .action-name { font-size: .85rem; font-weight: 600; margin-bottom: 3px; }
  .action-desc { font-size: .72rem; color: var(--muted); line-height: 1.4; }

  #log {
    margin-top: 16px;
    background: #0a0e13; border: 1px solid var(--border);
    border-radius: 10px; padding: 14px 16px;
    font-family: "JetBrains Mono", monospace;
    font-size: .75rem; color: var(--green);
    min-height: 60px; max-height: 200px;
    overflow-y: auto; white-space: pre-wrap; display: none;
  }

  .color-ok     { color: var(--green); }
  .color-warn   { color: var(--yellow); }
  .color-danger { color: var(--red); }

  footer { margin-top: 32px; text-align: center; font-size: .72rem; color: var(--muted); }
</style>
</head>
<body>

<header>
  <div class="logo">🍓</div>
  <div>
    <h1>RPi Monitor</h1>
    <div class="subtitle">Raspberry Pi &mdash; Sistema em tempo real</div>
  </div>
  <div class="pulse">
    <div class="pulse-dot"></div>
    <span id="last-update">&ndash;</span>
  </div>
</header>

<div class="grid">
  <div class="card">
    <div class="card-label">&#9889; CPU</div>
    <div class="card-value" id="cpu-val">&ndash;</div>
    <div class="bar-wrap"><div class="bar" id="cpu-bar"></div></div>
    <div class="bar-meta"><span id="cpu-cores">&ndash;</span><span id="cpu-freq">&ndash;</span></div>
  </div>
  <div class="card">
    <div class="card-label">&#129504; RAM</div>
    <div class="card-value" id="ram-val">&ndash;</div>
    <div class="bar-wrap"><div class="bar" id="ram-bar"></div></div>
    <div class="bar-meta"><span id="ram-used">&ndash;</span><span id="ram-total">&ndash;</span></div>
  </div>
  <div class="card">
    <div class="card-label">&#127777;&#65039; Temperatura</div>
    <div class="temp-grid">
      <div class="temp-item"><div class="temp-label">CPU</div><div class="temp-val" id="temp-cpu">&ndash;</div></div>
      <div class="temp-item"><div class="temp-label">GPU</div><div class="temp-val" id="temp-gpu">&ndash;</div></div>
      <div class="temp-item"><div class="temp-label">Uptime</div><div class="temp-val" style="font-size:1rem" id="uptime">&ndash;</div></div>
    </div>
  </div>
  <div class="card">
    <div class="card-label">&#127760; Rede</div>
    <div class="net-row"><span class="net-label">&#9650; Enviado</span><span class="net-val" id="net-sent">&ndash;</span></div>
    <div class="net-row"><span class="net-label">&#9660; Recebido</span><span class="net-val" id="net-recv">&ndash;</span></div>
    <div class="net-row" style="margin-bottom:0"><span class="net-label">IP Local</span><span class="net-val" id="net-ip">&ndash;</span></div>
  </div>
</div>

<div class="card" style="margin-bottom:16px">
  <div class="card-label">&#128190; Discos</div>
  <table class="disk-table">
    <thead><tr><th>Ponto</th><th>Tipo</th><th>Usado</th><th>Total</th><th>Uso</th><th></th></tr></thead>
    <tbody id="disk-body"></tbody>
  </table>
</div>

<div class="card" style="margin-bottom:24px">
  <div class="tm-header">
    <div class="card-label" style="margin-bottom:0">&#9881;&#65039; Task Manager</div>
    <input class="tm-search" id="proc-search" placeholder="Filtrar processo..." oninput="filterProcs()">
  </div>
  <div class="tm-tabs">
    <button class="tm-tab active" onclick="setSort('cpu',this)">&#9660; CPU</button>
    <button class="tm-tab" onclick="setSort('mem',this)">&#9660; RAM</button>
    <button class="tm-tab" onclick="setSort('pid',this)">PID</button>
    <button class="tm-tab" onclick="setSort('name',this)">Nome</button>
  </div>
  <table class="proc-table">
    <thead>
      <tr>
        <th style="width:52px">PID</th>
        <th>Nome</th>
        <th style="width:60px">CPU %</th>
        <th style="width:60px">RAM %</th>
        <th style="width:90px">RAM</th>
        <th style="width:70px"></th>
        <th style="width:110px;text-align:right">Acao</th>
      </tr>
    </thead>
    <tbody id="proc-body"></tbody>
  </table>
  <div class="tm-notice" id="proc-count"></div>
</div>

<div style="margin-bottom:24px">
  <div class="actions-title">&#129529; Limpeza de sistema</div>
  <div class="actions-grid">
    <button class="action-btn" onclick="runAction('drop_caches')">
      <span class="action-icon">&#128465;&#65039;</span>
      <div><div class="action-name">Drop Page Cache</div><div class="action-desc">Liberta page cache, dentries e inodes do kernel</div></div>
    </button>
    <button class="action-btn" onclick="runAction('apt_clean')">
      <span class="action-icon">&#128230;</span>
      <div><div class="action-name">APT Clean</div><div class="action-desc">Remove pacotes .deb em cache do apt</div></div>
    </button>
    <button class="action-btn" onclick="runAction('journalctl_vacuum')">
      <span class="action-icon">&#128203;</span>
      <div><div class="action-name">Vacuum Logs</div><div class="action-desc">Compacta logs do journald para 100 MB</div></div>
    </button>
    <button class="action-btn" onclick="runAction('tmp_clean')">
      <span class="action-icon">&#127754;</span>
      <div><div class="action-name">Limpar /tmp</div><div class="action-desc">Remove ficheiros temporarios antigos (mais de 7 dias)</div></div>
    </button>
    <button class="action-btn" onclick="runAction('thumbnail_clean')">
      <span class="action-icon">&#128444;&#65039;</span>
      <div><div class="action-name">Limpar Miniaturas</div><div class="action-desc">Apaga cache de thumbnails do utilizador</div></div>
    </button>
    <button class="action-btn" onclick="runAction('pip_clean')">
      <span class="action-icon">&#128013;</span>
      <div><div class="action-name">Pip Cache</div><div class="action-desc">Remove cache de pacotes Python (pip)</div></div>
    </button>
  </div>
  <div id="log"></div>
</div>

<footer>RPi Monitor &middot; atualiza a cada 3s &middot; <span id="hostname">&ndash;</span></footer>

<script>
var allProcs = [];
var sortKey = 'cpu';
var filterStr = '';

function barColor(pct) {
  if (pct < 60) return 'var(--green)';
  if (pct < 85) return 'var(--yellow)';
  return 'var(--red)';
}

function colorClass(pct) {
  if (pct < 60) return 'color-ok';
  if (pct < 85) return 'color-warn';
  return 'color-danger';
}

function fmt(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
  if (bytes < 1073741824) return (bytes / 1048576).toFixed(1) + ' MB';
  return (bytes / 1073741824).toFixed(2) + ' GB';
}

function setSort(key, btn) {
  sortKey = key;
  document.querySelectorAll('.tm-tab').forEach(function(b) { b.classList.remove('active'); });
  btn.classList.add('active');
  renderProcs();
}

function filterProcs() {
  filterStr = document.getElementById('proc-search').value.toLowerCase();
  renderProcs();
}

function renderProcs() {
  var procs = allProcs.slice();
  if (filterStr) {
    procs = procs.filter(function(p) {
      return p.name.toLowerCase().indexOf(filterStr) >= 0 || String(p.pid).indexOf(filterStr) >= 0;
    });
  }
  procs.sort(function(a, b) {
    if (sortKey === 'name') return a.name.localeCompare(b.name);
    if (sortKey === 'pid') return a.pid - b.pid;
    return b[sortKey] - a[sortKey];
  });
  var rows = procs.map(function(p) {
    var memPct = p.mem.toFixed(1);
    var memAbs = fmt(p.mem_bytes || 0);
    var barW = Math.min(p.mem * 5, 100);
    return '<tr>' +
      '<td style="color:var(--muted);font-family:monospace;font-size:.72rem">' + p.pid + '</td>' +
      '<td style="font-weight:500;max-width:160px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="' + p.name + '">' + p.name + '</td>' +
      '<td class="' + colorClass(p.cpu) + '" style="font-family:monospace">' + p.cpu.toFixed(1) + '%</td>' +
      '<td class="' + colorClass(p.mem) + '" style="font-family:monospace">' + memPct + '%</td>' +
      '<td style="color:var(--muted);font-family:monospace;font-size:.72rem">' + memAbs + '</td>' +
      '<td><div class="mini-bar-wrap" style="width:60px"><div class="mini-bar" style="width:' + barW + '%;background:' + barColor(p.mem * 5) + '"></div></div></td>' +
      '<td style="text-align:right">' +
        '<button class="kill-btn" onclick="killProc(' + p.pid + ',&quot;term&quot;)">term</button>' +
        '<button class="kill-btn force" onclick="killProc(' + p.pid + ',&quot;kill&quot;)">kill -9</button>' +
      '</td>' +
      '</tr>';
  });
  document.getElementById('proc-body').innerHTML = rows.join('');
  document.getElementById('proc-count').textContent = procs.length + ' processos' + (filterStr ? ' (filtrado)' : '');
}

async function refresh() {
  try {
    var d = await fetch('/api/stats').then(function(r) { return r.json(); });

    var cp = d.cpu.percent;
    document.getElementById('cpu-val').textContent = cp.toFixed(1) + '%';
    document.getElementById('cpu-val').className = 'card-value ' + colorClass(cp);
    document.getElementById('cpu-bar').style.width = cp + '%';
    document.getElementById('cpu-bar').style.background = barColor(cp);
    document.getElementById('cpu-cores').textContent = d.cpu.cores + ' nucleos';
    document.getElementById('cpu-freq').textContent = d.cpu.freq ? d.cpu.freq.toFixed(0) + ' MHz' : '';

    var rp = d.ram.percent;
    document.getElementById('ram-val').textContent = rp.toFixed(1) + '%';
    document.getElementById('ram-val').className = 'card-value ' + colorClass(rp);
    document.getElementById('ram-bar').style.width = rp + '%';
    document.getElementById('ram-bar').style.background = barColor(rp);
    document.getElementById('ram-used').textContent = fmt(d.ram.used) + ' usados';
    document.getElementById('ram-total').textContent = fmt(d.ram.total) + ' total';

    var tc = document.getElementById('temp-cpu');
    var tg = document.getElementById('temp-gpu');
    if (d.temp.cpu !== null) {
      tc.textContent = d.temp.cpu.toFixed(1) + 'C';
      tc.className = 'temp-val ' + (d.temp.cpu > 75 ? 'color-danger' : d.temp.cpu > 60 ? 'color-warn' : 'color-ok');
    } else { tc.textContent = 'N/D'; }
    tg.textContent = d.temp.gpu !== null ? d.temp.gpu.toFixed(1) + 'C' : 'N/D';

    var up = d.uptime;
    document.getElementById('uptime').textContent = Math.floor(up / 3600) + 'h ' + Math.floor((up % 3600) / 60) + 'm';
    document.getElementById('hostname').textContent = d.hostname;

    document.getElementById('net-sent').textContent = fmt(d.net.bytes_sent);
    document.getElementById('net-recv').textContent = fmt(d.net.bytes_recv);
    document.getElementById('net-ip').textContent = d.net.ip || '-';

    document.getElementById('disk-body').innerHTML = d.disks.map(function(disk) {
      var pct = disk.percent;
      return '<tr>' +
        '<td>' + disk.mountpoint + '</td>' +
        '<td style="color:var(--muted)">' + disk.fstype + '</td>' +
        '<td style="font-family:monospace">' + fmt(disk.used) + '</td>' +
        '<td style="font-family:monospace;color:var(--muted)">' + fmt(disk.total) + '</td>' +
        '<td style="font-family:monospace" class="' + colorClass(pct) + '">' + pct.toFixed(1) + '%</td>' +
        '<td><div class="mini-bar-wrap"><div class="mini-bar" style="width:' + pct + '%;background:' + barColor(pct) + '"></div></div></td>' +
        '</tr>';
    }).join('');

    allProcs = d.processes;
    renderProcs();

    document.getElementById('last-update').textContent = new Date().toLocaleTimeString('pt-PT');
    document.querySelector('.pulse-dot').style.background = 'var(--green)';
  } catch(e) {
    document.querySelector('.pulse-dot').style.background = 'var(--red)';
  }
}

async function runAction(action) {
  var log = document.getElementById('log');
  log.style.display = 'block';
  log.textContent = 'A executar ' + action + '...';
  document.querySelectorAll('.action-btn').forEach(function(b) { b.disabled = true; });
  try {
    var r = await fetch('/api/action/' + action, { method: 'POST' });
    var d = await r.json();
    log.textContent = (d.success ? 'OK  ' : 'ERRO  ') + d.output;
  } catch(e) {
    log.textContent = 'Erro: ' + e;
  }
  document.querySelectorAll('.action-btn').forEach(function(b) { b.disabled = false; });
  refresh();
}

async function killProc(pid, mode) {
  if (!confirm((mode === 'kill' ? 'SIGKILL (forcado)' : 'SIGTERM') + ' ao processo ' + pid + '?')) return;
  var log = document.getElementById('log');
  log.style.display = 'block';
  log.textContent = 'A enviar sinal ao PID ' + pid + '...';
  try {
    var r = await fetch('/api/kill/' + pid + '?mode=' + mode, { method: 'POST' });
    var d = await r.json();
    log.textContent = (d.success ? 'OK  ' : 'ERRO  ') + d.output;
  } catch(e) {
    log.textContent = 'Erro: ' + e;
  }
  setTimeout(refresh, 800);
}

refresh();
setInterval(refresh, 3000);
</script>
</body>
</html>'''


@app.route('/')
def index():
    return render_template_string(HTML)


@app.route('/api/stats')
def stats():
    cpu_freq = psutil.cpu_freq()
    ram = psutil.virtual_memory()

    temp_cpu = None
    temp_gpu = None
    try:
        temps = psutil.sensors_temperatures()
        for key in ('cpu_thermal', 'coretemp', 'cpu-thermal', 'soc_thermal'):
            if key in temps and temps[key]:
                temp_cpu = temps[key][0].current
                break
    except Exception:
        pass
    try:
        result = subprocess.run(['vcgencmd', 'measure_temp'], capture_output=True, text=True, timeout=2)
        val = result.stdout.strip().replace('temp=', '').replace("'C", '')
        temp_gpu = float(val)
    except Exception:
        pass

    net = psutil.net_io_counters()
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
    except Exception:
        ip = None

    disks = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
            disks.append({
                'mountpoint': part.mountpoint,
                'fstype': part.fstype,
                'used': usage.used,
                'total': usage.total,
                'percent': usage.percent,
            })
        except Exception:
            pass

    procs = []
    for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent', 'memory_info']):
        try:
            procs.append({
                'pid': p.info['pid'],
                'name': p.info['name'],
                'cpu': p.info['cpu_percent'] or 0,
                'mem': p.info['memory_percent'] or 0,
                'mem_bytes': p.info['memory_info'].rss if p.info['memory_info'] else 0,
            })
        except Exception:
            pass
    procs.sort(key=lambda x: x['cpu'], reverse=True)
    procs = procs[:50]

    return {
        'cpu': {
            'percent': psutil.cpu_percent(interval=1),
            'cores': psutil.cpu_count(logical=True),
            'freq': cpu_freq.current if cpu_freq else None,
        },
        'ram': {'percent': ram.percent, 'used': ram.used, 'total': ram.total},
        'temp': {'cpu': temp_cpu, 'gpu': temp_gpu},
        'uptime': int(time.time() - psutil.boot_time()),
        'hostname': os.uname().nodename,
        'net': {'bytes_sent': net.bytes_sent, 'bytes_recv': net.bytes_recv, 'ip': ip},
        'disks': disks,
        'processes': procs,
    }


ACTIONS = {
    'drop_caches':       {'cmd': 'sync && echo 3 > /proc/sys/vm/drop_caches', 'shell': True},
    'apt_clean':         {'cmd': ['apt-get', 'clean', '-y'], 'shell': False},
    'journalctl_vacuum': {'cmd': 'journalctl --vacuum-size=100M', 'shell': True},
    'tmp_clean':         {'cmd': 'find /tmp -type f -atime +7 -delete 2>/dev/null; echo Done', 'shell': True},
    'thumbnail_clean':   {'cmd': 'rm -rf ~/.cache/thumbnails/* 2>/dev/null; echo Done', 'shell': True},
    'pip_clean':         {'cmd': 'pip3 cache purge 2>&1 || echo Sem cache pip', 'shell': True},
}


@app.route('/api/action/<name>', methods=['POST'])
def run_action(name):
    if name not in ACTIONS:
        return {'success': False, 'output': 'Acao desconhecida'}, 400
    action = ACTIONS[name]
    try:
        result = subprocess.run(action['cmd'], shell=action['shell'],
                                capture_output=True, text=True, timeout=30)
        output = (result.stdout + result.stderr).strip() or 'Concluido sem saida.'
        return {'success': result.returncode == 0, 'output': output}
    except subprocess.TimeoutExpired:
        return {'success': False, 'output': 'Timeout ao executar comando.'}
    except Exception as e:
        return {'success': False, 'output': str(e)}


@app.route('/api/kill/<int:pid>', methods=['POST'])
def kill_process(pid):
    mode = request.args.get('mode', 'term')
    if pid in {1, os.getpid()}:
        return {'success': False, 'output': 'Processo protegido.'}
    try:
        p = psutil.Process(pid)
        name = p.name()
        sig = signal.SIGKILL if mode == 'kill' else signal.SIGTERM
        p.send_signal(sig)
        label = 'SIGKILL' if mode == 'kill' else 'SIGTERM'
        return {'success': True, 'output': label + ' enviado ao processo ' + name + ' (PID ' + str(pid) + ').'}
    except psutil.NoSuchProcess:
        return {'success': False, 'output': 'Processo ' + str(pid) + ' nao encontrado.'}
    except psutil.AccessDenied:
        return {'success': False, 'output': 'Acesso negado. Corre a app como root.'}
    except Exception as e:
        return {'success': False, 'output': str(e)}


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=8080, debug=False)
