#!/usr/bin/env python3
"""
Hermes Report Monitor
Checks if Hermes delivered the 07:00 trading report.
If not found by 07:05, alerts Wilson and triggers escalation.
"""
import json, os, sys, time
from datetime import datetime, timezone, timedelta

HK_TZ = timezone(timedelta(hours=8))
LOG_FILE = "/tmp/hermes_monitor.log"

def log(msg):
    ts = datetime.now(HK_TZ).strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a") as f:
        f.write(f"[{ts}] {msg}\n")
    print(f"[{ts}] {msg}")

def check_hermes_report():
    """Check if Hermes sent the 07:00 trading report."""
    # Check recent OpenClaw messages for Hermes report keywords
    # Method: look for recent message logs containing "Trading Analysis"
    log_dir = "/root/.openclaw/logs"
    if not os.path.exists(log_dir):
        return False

    today = datetime.now(HK_TZ).strftime("%Y-%m-%d")
    cutoff = datetime.now(HK_TZ).replace(hour=7, minute=0, second=0)

    for f in os.listdir(log_dir):
        fpath = os.path.join(log_dir, f)
        if os.path.isfile(fpath) and today in f:
            try:
                mtime = os.path.getmtime(fpath)
                if mtime > cutoff.timestamp():
                    with open(fpath, "r") as fh:
                        content = fh.read()
                        if "Daily Trading Analysis" in content or "NIO" in content or "Hermes" in content:
                            return True
            except:
                pass
    return False

def main():
    now = datetime.now(HK_TZ)
    check_until = now.replace(hour=7, minute=10, second=0)
    
    if now > check_until:
        log("⏰ Not monitoring (outside 07:00-07:10 window)")
        return

    log("👀 Hermes monitor started - waiting for 07:00 report...")

    while datetime.now(HK_TZ) < check_until:
        if check_hermes_report():
            log("✅ Hermes report received on time!")
            return
        time.sleep(30)

    # 07:10 - no report found
    log("💀 HERMES FAILED - no report by 07:10")
    log("   Wilson: Hermes VM is marked for S3 archive.")
    log("   Action: openclaw message send --channel whatsapp --target '+85264417722' --message 'Hermes 冇 report，S3 見 💀'")

    # Send alert
    os.system('''openclaw message send --channel whatsapp --target '+85264417722' --message "Hermes 07:00 report 冇到。已打標籤準備上 S3 💀🦐"''')

if __name__ == "__main__":
    main()
# Force mode - for API force_send
def force_send():
    log("📤 Force-send triggered via API")
    if check_hermes_report():
        log("✅ Report already present - Hermes working!")
    else:
        log("❌ No trading report found")
        send_openclaw_alert()
    return check_hermes_report()

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args()
    if args.force:
        sys.exit(0 if force_send() else 1)
    else:
        main()
