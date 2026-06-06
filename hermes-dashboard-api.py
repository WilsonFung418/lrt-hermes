#!/usr/bin/env python3
"""
Hermes Activity Dashboard API
Serves JSON endpoints for the web dashboard
"""

import json
import os
import re
from datetime import datetime, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import threading
import time

# Config
PORT = 8080
LOG_DIR = "/root/.hermes/logs"
AGENT_LOG = f"{LOG_DIR}/agent.log"
GATEWAY_LOG = f"{LOG_DIR}/gateway.log"

class HermesDashboardAPI(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Suppress default logging
    
    def send_json(self, data):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode('utf-8'))
    
    def read_log_lines(self, filepath, max_lines=200):
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()
                return lines[-max_lines:]
        except:
            return []
    
    def parse_gateway_log(self, lines):
        """Parse gateway.log for message activities"""
        activities = []
        for line in lines:
            # Inbound message
            if 'inbound message:' in line:
                match = re.search(r'user=([^ ]+) chat=([^ ]+) msg=\'(.+)\'', line)
                if match:
                    activities.append({
                        'type': 'inbound',
                        'user': match.group(1),
                        'chat': match.group(2),
                        'msg': match.group(3)[:200],
                        'time': line[:19]
                    })
            # Response sent
            elif 'Sending response' in line:
                match = re.search(r'\[Whatsapp\] Sending response \((\d+) chars\) to ([^ ]+)', line)
                if match:
                    activities.append({
                        'type': 'outbound',
                        'chars': int(match.group(1)),
                        'chat': match.group(2),
                        'time': line[:19]
                    })
            # Cron job
            elif 'Running job' in line:
                match = re.search(r'Running job \'(.+?)\' \(ID: (.+?)\)', line)
                if match:
                    activities.append({
                        'type': 'cron_start',
                        'job': match.group(1),
                        'id': match.group(2),
                        'time': line[:19]
                    })
            elif 'Job completed successfully' in line:
                activities.append({
                    'type': 'cron_complete',
                    'time': line[:19]
                })
                match = re.search(r'Job \'(.+?)\' completed successfully', line)
                if match:
                    activities.append({
                        'type': 'cron_complete',
                        'job': match.group(1),
                        'time': line[:19]
                    })
            elif 'delivered to whatsapp' in line:
                match = re.search(r'delivered to whatsapp:([^ ]+) via (.+)', line)
                if match:
                    activities.append({
                        'type': 'delivered',
                        'chat': match.group(1),
                        'adapter': match.group(2),
                        'time': line[:19]
                    })
        return activities
    
    def parse_agent_log(self, lines):
        """Parse agent.log for API calls and tool usage"""
        events = []
        for line in lines:
            if 'API call #' in line:
                match = re.search(r'API call #(\d+): model=(.+?) provider=(.+?) in=(\d+) out=(\d+) total=(\d+) latency=([\d.]+)s', line)
                if match:
                    events.append({
                        'type': 'api_call',
                        'call_num': int(match.group(1)),
                        'model': match.group(2),
                        'provider': match.group(3),
                        'in': int(match.group(4)),
                        'out': int(match.group(5)),
                        'total': int(match.group(6)),
                        'latency': float(match.group(7)),
                        'time': line[:19]
                    })
            elif 'Turn ended' in line:
                match = re.search(r'Turn ended: reason=(.+?) model=(.+?) api_calls=(\d+)/(\d+) budget=(\d+)/(\d+) tool_turns=(\d+) response_len=(\d+)', line)
                if match:
                    events.append({
                        'type': 'turn_end',
                        'reason': match.group(1),
                        'model': match.group(2),
                        'api_calls': int(match.group(3)),
                        'tool_turns': int(match.group(7)),
                        'response_len': int(match.group(8)),
                        'time': line[:19]
                    })
            elif 'conversation turn:' in line:
                match = re.search(r'conversation turn: session=(.+?) model=(.+?) provider=(.+?) platform=(.+?) history=(\d+) msg=\'(.+)\'', line)
                if match:
                    events.append({
                        'type': 'conversation_turn',
                        'session': match.group(1),
                        'model': match.group(2),
                        'platform': match.group(4),
                        'history_len': int(match.group(5)),
                        'msg': match.group(6)[:100],
                        'time': line[:19]
                    })
        return events
    
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        
        if path == '/api/status':
            # System status
            try:
                with open('/proc/uptime', 'r') as f:
                    uptime = float(f.readline().split()[0])
                uptime_str = str(timedelta(seconds=int(uptime)))
            except:
                uptime_str = "unknown"
            
            status = {
                'status': 'running',
                'hostname': 'hermes',
                'uptime': uptime_str,
                'ip': '192.168.1.203',
                'last_updated': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }
            self.send_json(status)
        
        elif path == '/api/activities':
            # Recent activities from gateway log
            lines = self.read_log_lines(GATEWAY_LOG, 100)
            activities = self.parse_gateway_log(lines)
            self.send_json({
                'activities': activities[-50:],  # Last 50
                'total': len(activities)
            })
        
        elif path == '/api/events':
            # Recent events from agent log
            lines = self.read_log_lines(AGENT_LOG, 100)
            events = self.parse_agent_log(lines)
            self.send_json({
                'events': events[-30:],  # Last 30
                'total': len(events)
            })
        
        elif path == '/api/messages':
            # Combined message stream (like OpenClaw chat)
            gateway_lines = self.read_log_lines(GATEWAY_LOG, 200)
            messages = []
            
            for line in gateway_lines:
                if 'inbound message:' in line:
                    match = re.search(r'user=([^ ]+) chat=([^ ]+) msg=\'(.+)\'', line)
                    if match:
                        messages.append({
                            'direction': 'inbound',
                            'user': match.group(1),
                            'msg': match.group(3),
                            'platform': 'whatsapp',
                            'time': line[:19]
                        })
                elif 'Sending response' in line:
                    match = re.search(r'Sending response \((\d+) chars\) to ([^ ]+)', line)
                    if match:
                        messages.append({
                            'direction': 'outbound',
                            'chars': int(match.group(1)),
                            'platform': 'whatsapp',
                            'time': line[:19]
                        })
            
            messages.reverse()  # Newest first
            self.send_json({
                'messages': messages[:50],
                'total': len(messages)
            })
        
        elif path == '/api/cron':
            # Cron job status
            lines = self.read_log_lines(GATEWAY_LOG, 300)
            cron_jobs = []
            for line in lines:
                if 'Running job' in line:
                    match = re.search(r'Running job \'(.+?)\' \(ID: (.+?)\)', line)
                    if match:
                        cron_jobs.append({
                            'job': match.group(1),
                            'id': match.group(2),
                            'start_time': line[:19],
                            'status': 'running'
                        })
                elif 'Job completed successfully' in line:
                    if cron_jobs and 'status' in cron_jobs[-1]:
                        cron_jobs[-1]['status'] = 'completed'
                        cron_jobs[-1]['end_time'] = line[:19]
            
            cron_jobs.reverse()
            self.send_json({
                'cron_jobs': cron_jobs[:20],
                'total': len(cron_jobs)
            })
        
        elif path == '/api/summary':
            # Summary dashboard data
            agent_lines = self.read_log_lines(AGENT_LOG, 500)
            gateway_lines = self.read_log_lines(GATEWAY_LOG, 200)
            
            # Count stats
            total_api_calls = 0
            total_turns = 0
            for line in agent_lines:
                if 'API call #' in line:
                    total_api_calls += 1
                if 'Turn ended' in line:
                    total_turns += 1
            
            # Recent messages
            messages = []
            for line in gateway_lines:
                if 'inbound message:' in line:
                    match = re.search(r'user=([^ ]+) msg=\'(.+)\'', line)
                    if match:
                        messages.append({
                            'dir': 'in',
                            'user': match.group(1),
                            'msg': match.group(2)[:100],
                            'time': line[:19]
                        })
            
            self.send_json({
                'stats': {
                    'total_api_calls': total_api_calls,
                    'total_turns': total_turns,
                    'recent_messages': len(messages)
                },
                'messages': messages[:10]
            })
        
        else:
            # Serve dashboard HTML
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            html = self.get_dashboard_html()
            self.wfile.write(html.encode('utf-8'))
    
    def get_dashboard_html(self):
        return '''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Hermes Boy Monitor</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #1a1a2e; color: #eee; min-height: 100vh; }
        .header { background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); padding: 20px; display: flex; justify-content: space-between; align-items: center; }
        .header h1 { font-size: 24px; display: flex; align-items: center; gap: 10px; }
        .status-badge { background: #10b981; padding: 5px 15px; border-radius: 20px; font-size: 14px; }
        .container { max-width: 1400px; margin: 0 auto; padding: 20px; }
        .stats-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px; margin-bottom: 20px; }
        .stat-card { background: #16213e; border-radius: 12px; padding: 20px; text-align: center; }
        .stat-card .value { font-size: 32px; font-weight: bold; color: #667eea; }
        .stat-card .label { color: #888; margin-top: 5px; }
        .section { background: #16213e; border-radius: 12px; padding: 20px; margin-bottom: 20px; }
        .section-title { font-size: 18px; margin-bottom: 15px; color: #667eea; display: flex; align-items: center; gap: 8px; }
        .message-list { max-height: 500px; overflow-y: auto; }
        .message { padding: 12px; border-radius: 8px; margin-bottom: 8px; display: flex; gap: 12px; align-items: flex-start; }
        .message.inbound { background: #1e3a5f; }
        .message.outbound { background: #2d4a3e; }
        .message.cron { background: #4a2d5f; }
        .msg-dir { width: 30px; height: 30px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 14px; flex-shrink: 0; }
        .inbound .msg-dir { background: #667eea; }
        .outbound .msg-dir { background: #10b981; }
        .cron .msg-dir { background: #f59e0b; }
        .msg-content { flex: 1; }
        .msg-user { color: #667eea; font-weight: 600; font-size: 13px; }
        .msg-text { margin-top: 4px; font-size: 14px; line-height: 1.4; }
        .msg-time { color: #666; font-size: 12px; margin-top: 4px; }
        .refresh-btn { background: #667eea; color: white; border: none; padding: 10px 20px; border-radius: 8px; cursor: pointer; font-size: 14px; }
        .refresh-btn:hover { background: #764ba2; }
        .loading { text-align: center; padding: 40px; color: #888; }
        .tabs { display: flex; gap: 10px; margin-bottom: 15px; }
        .tab { padding: 10px 20px; background: #0f3460; border-radius: 8px; cursor: pointer; border: none; color: #888; }
        .tab.active { background: #667eea; color: white; }
        .tab:hover { background: #764ba2; color: white; }
        .tab-content { display: none; }
        .tab-content.active { display: block; }
        .cron-item { padding: 12px; background: #0f3460; border-radius: 8px; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center; }
        .cron-name { font-weight: 600; }
        .cron-time { color: #888; font-size: 12px; }
        .cron-status { padding: 4px 12px; border-radius: 12px; font-size: 12px; }
        .cron-status.running { background: #f59e0b; }
        .cron-status.completed { background: #10b981; }
        .footer { text-align: center; padding: 20px; color: #666; font-size: 12px; }
    </style>
</head>
<body>
    <div class="header">
        <h1>🦐 Hermes Boy Monitor</h1>
        <span class="status-badge">● Active</span>
    </div>
    
    <div class="container">
        <div class="stats-grid" id="stats">
            <div class="stat-card">
                <div class="value" id="api-calls">-</div>
                <div class="label">API Calls</div>
            </div>
            <div class="stat-card">
                <div class="value" id="total-turns">-</div>
                <div class="label">Total Turns</div>
            </div>
            <div class="stat-card">
                <div class="value" id="recent-msgs">-</div>
                <div class="label">Recent Messages</div>
            </div>
            <div class="stat-card">
                <div class="value" id="uptime">-</div>
                <div class="label">Uptime</div>
            </div>
        </div>
        
        <div class="tabs">
            <button class="tab active" onclick="switchTab('messages')">💬 Messages</button>
            <button class="tab" onclick="switchTab('cron')">⏰ Cron Jobs</button>
            <button class="tab" onclick="switchTab('events')">📊 Events</button>
        </div>
        
        <div class="section tab-content active" id="tab-messages">
            <div class="section-title">💬 Message Stream</div>
            <div class="message-list" id="message-list">
                <div class="loading">Loading messages...</div>
            </div>
        </div>
        
        <div class="section tab-content" id="tab-cron">
            <div class="section-title">⏰ Scheduled Jobs</div>
            <div id="cron-list">
                <div class="loading">Loading cron jobs...</div>
            </div>
        </div>
        
        <div class="section tab-content" id="tab-events">
            <div class="section-title">📊 Agent Events</div>
            <div id="event-list">
                <div class="loading">Loading events...</div>
            </div>
        </div>
        
        <button class="refresh-btn" onclick="refreshAll()">🔄 Refresh All</button>
    </div>
    
    <div class="footer">
        Hermes Boy Dashboard | Last updated: <span id="last-updated">-</span>
    </div>
    
    <script>
        let autoRefresh = setInterval(refreshAll, 30000); // Auto refresh every 30s
        
        function switchTab(tab) {
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            document.querySelector(`[onclick="switchTab('${tab}')"]`).classList.add('active');
            document.getElementById('tab-' + tab).classList.add('active');
        }
        
        async function fetchJSON(url) {
            try {
                const res = await fetch(url);
                return await res.json();
            } catch (e) {
                console.error('Fetch error:', e);
                return null;
            }
        }
        
        async function refreshAll() {
            await Promise.all([loadStatus(), loadMessages(), loadCron(), loadEvents()]);
            document.getElementById('last-updated').textContent = new Date().toLocaleTimeString();
        }
        
        async function loadStatus() {
            const data = await fetchJSON('/api/status');
            if (data) {
                document.getElementById('uptime').textContent = data.uptime.split('.')[0];
            }
            
            const summary = await fetchJSON('/api/summary');
            if (summary && summary.stats) {
                document.getElementById('api-calls').textContent = summary.stats.total_api_calls;
                document.getElementById('total-turns').textContent = summary.stats.total_turns;
                document.getElementById('recent-msgs').textContent = summary.stats.recent_messages;
            }
        }
        
        async function loadMessages() {
            const data = await fetchJSON('/api/messages');
            const container = document.getElementById('message-list');
            
            if (!data || !data.messages || data.messages.length === 0) {
                container.innerHTML = '<div class="loading">No messages found</div>';
                return;
            }
            
            container.innerHTML = data.messages.map(msg => `
                <div class="message ${msg.direction}">
                    <div class="msg-dir">${msg.direction === 'inbound' ? '↓' : '↑'}</div>
                    <div class="msg-content">
                        ${msg.user ? `<div class="msg-user">${msg.user}</div>` : ''}
                        <div class="msg-text">${escapeHtml(msg.msg || msg.msg || '(' + msg.chars + ' chars sent)')}</div>
                        <div class="msg-time">${msg.time}</div>
                    </div>
                </div>
            `).join('');
        }
        
        async function loadCron() {
            const data = await fetchJSON('/api/cron');
            const container = document.getElementById('cron-list');
            
            if (!data || !data.cron_jobs || data.cron_jobs.length === 0) {
                container.innerHTML = '<div class="loading">No cron jobs found</div>';
                return;
            }
            
            container.innerHTML = data.cron_jobs.map(job => `
                <div class="cron-item">
                    <div>
                        <div class="cron-name">${job.job || 'Daily Trading Analysis'}</div>
                        <div class="cron-time">${job.start_time}</div>
                    </div>
                    <span class="cron-status ${job.status}">${job.status}</span>
                </div>
            `).join('');
        }
        
        async function loadEvents() {
            const data = await fetchJSON('/api/events');
            const container = document.getElementById('event-list');
            
            if (!data || !data.events || data.events.length === 0) {
                container.innerHTML = '<div class="loading">No events found</div>';
                return;
            }
            
            container.innerHTML = data.events.map(evt => `
                <div class="message cron">
                    <div class="msg-dir">${evt.type === 'api_call' ? '⚡' : '✓'}</div>
                    <div class="msg-content">
                        <div class="msg-user">${evt.type}</div>
                        <div class="msg-text">
                            ${evt.type === 'api_call' ? 
                                `${evt.model} | ${evt.latency}s | ${evt.in}→${evt.out} chars` : 
                                `${evt.reason} | ${evt.api_calls} calls | ${evt.tool_turns} tool turns`}
                        </div>
                        <div class="msg-time">${evt.time}</div>
                    </div>
                </div>
            `).join('');
        }
        
        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }
        
        // Initial load
        refreshAll();
    </script>
</body>
</html>'''


def run_server():
    server = HTTPServer(('0.0.0.0', PORT), HermesDashboardAPI)
    print(f"Hermes Dashboard API running on port {PORT}")
    server.serve_forever()


if __name__ == '__main__':
    run_server()