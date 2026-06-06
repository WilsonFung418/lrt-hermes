<?php
/**
 * Hermes Agent API
 * Proxies requests to Python control server on localhost:18889
 * Auth: Set USERNAME and PASSWORD constants below
 */

session_start();

header('Content-Type: application/json');
header('Cache-Control: no-store, no-cache, must-revalidate');
header('X-Content-Type-Options: nosniff');
header('Access-Control-Allow-Origin: *');
header('Access-Control-Allow-Headers: Authorization, Content-Type');

define('USERNAME', 'YOUR_USERNAME');
define('PASSWORD', 'YOUR_PASSWORD');
define('CTRL_HOST', '127.0.0.1');
define('CTRL_PORT',18889);

/* ── Auth ─────────────────────────────────────────────── */
$auth_ok = false;
if (isset($_SERVER['PHP_AUTH_USER']) && $_SERVER['PHP_AUTH_USER'] === USERNAME && $_SERVER['PHP_AUTH_PW'] === PASSWORD) {
    $auth_ok = true;
    $_SESSION['hermes_auth'] = true;
} elseif (isset($_SESSION['hermes_auth']) && $_SESSION['hermes_auth'] === true) {
    $auth_ok = true;
}

if (!$auth_ok) {
    http_response_code(401);
    header('WWW-Authenticate: Basic realm="Hermes Agent Dashboard"');
    echo json_encode(['error' => 'Unauthorized', 'time' => date('Y-m-d H:i:s')]);
    exit;
}

/* ── HTTP call to Python control server ──────────────── */
function ctrl_get($action, $timeout = 60) {
    $url = 'http://' . CTRL_HOST . ':' . CTRL_PORT . '/?action=' . urlencode($action);
    $ctx = stream_context_create([
        'http' => [
            'timeout' => $timeout,
            'ignore_errors' => true,
            'header' => "Authorization: Basic " . base64_encode(USERNAME . ':' . PASSWORD) . "\r\n",
        ],
        'ssl' => ['verify_peer' => false, 'verify_peer_name' => false],
    ]);

    $response = @file_get_contents($url, false, $ctx);
    return $response;
}

/* ── Handlers ────────────────────────────────────────── */
$action = $_GET['action'] ?? $_POST['action'] ?? '';

$result = [
    'action' => $action,
    'time' => date('Y-m-d H:i:s'),
];

switch ($action) {

    case 'status':
        $raw = ctrl_get('status', 30);
        $data = $raw !== false ? json_decode($raw, true) : null;

        $result['running'] = ($data['running'] ?? false) === true;
        $result['output'] = $data['raw_ps'] ?? '';
        $result['last_report_time'] = $data['last_log'] ? substr($data['last_log'], 0, 100) : null;
        $result['log_info'] = $data['log_info'] ?? '';
        $result['hint'] = $result['running']
            ? 'Hermes monitor is running normally.'
            : 'Hermes monitor is not running.';
        break;

    case 'force_send':
        $raw = ctrl_get('force_send', 120);
        $data = $raw !== false ? json_decode($raw, true) : null;

        $result['output'] = $data['force_send'] ?? $raw ?? '';
        $result['message'] = ($data['force_send'] ?? '') !== ''
            ? 'Report send triggered successfully.'
            : 'Report send may have completed.';
        break;

    case 'restart':
        $raw = ctrl_get('restart', 30);
        $data = $raw !== false ? json_decode($raw, true) : null;

        $result['output'] = $data['restart_output'] ?? $raw ?? '';
        $result['restarted'] = ($data['restarted'] ?? false) === true;
        $result['message'] = ($data['restarted'] ?? false)
            ? 'Monitor restarted successfully.'
            : 'Monitor restart may have failed — check status.';
        break;

    case 'logs':
        $raw = ctrl_get('logs', 30);
        $data = $raw !== false ? json_decode($raw, true) : null;

        $monitorLog = $data['hermes_log'] ?? '';
        $financialLog = $data['financial_log'] ?? '';
        $combined = [];
        if (trim($monitorLog)) {
            $combined[] = "=== HERMES MONITOR LOG ===\n" . trim($monitorLog);
        }
        if (trim($financialLog)) {
            $combined[] = "\n=== FINANCIAL REPORT LOG ===\n" . trim($financialLog);
        }
        if (empty($combined)) {
            $combined[] = "No logs found. Ensure hermes_monitor has been run at least once.";
        }

        $joined = implode("\n", $combined);
        $result['logs'] = $joined;
        $result['output'] = $joined;
        $result['lines'] = $data['log_lines'] ?? substr_count($joined, "\n") + 1;
        break;

    case 'ping':
        $raw = ctrl_get('ping', 10);
        $data = $raw !== false ? json_decode($raw, true) : null;

        $result['pong'] = ($data['pong'] ?? '') === 'pong';
        $result['reachable'] = ($data['reachable'] ?? false) === true;
        $result['monitor_exists'] = ($data['monitor_exists'] ?? false) === true;
        $result['message'] = 'Hermes control service is reachable.';
        break;

    default:
        http_response_code(400);
        $result['error'] = 'Unknown action.';
        $result['available'] = ['status', 'force_send', 'restart', 'logs', 'ping'];
        echo json_encode($result, JSON_UNESCAPED_UNICODE);
        exit;
}

// If raw response failed, add error
if (($raw ?? false) === false) {
    $result['error'] = 'Could not reach control server on port 18889.';
}

echo json_encode($result, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE);