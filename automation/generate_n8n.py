"""Generate importable n8n workflow files.

    python automation/generate_n8n.py

Each scheduled job calls the engine with `wait=true`, so a failing job returns
HTTP 500 and n8n's error workflow sends a notification. The engine API key is
stored as an n8n "Header Auth" credential (name: X-API-Key) — never in the JSON.
"""

import json
from pathlib import Path

ENGINE = "http://engine:8000"  # docker-compose service name; change in n8n if hosted elsewhere
OUT = Path(__file__).parent / "n8n"

JOBS = [
    # (name, cron (UTC), path, timeout ms, description)
    ("Morning research run", "7 11 * * *", "/jobs/morning?sport=NFL&wait=true", 1_800_000,
     "Collect fixtures/results/stats, then forecast every NFL game in the next 7 days"),
    ("Hourly news & injuries", "23 * * * *", "/jobs/hourly_news?sport=NFL&wait=true", 600_000,
     "Refresh official injury reports and lineup information"),
    ("Pre-event revalidation (T-3h / T-1h / T-15m)", "*/15 * * * *", "/jobs/stage_check?sport=NFL&wait=true", 840_000,
     "Every 15 minutes: games entering the 3h, 1h or 15m window are re-validated and re-forecast"),
    ("Post-event results", "41 3,5,7,9 * * *", "/jobs/post_event?sport=NFL&wait=true", 1_200_000,
     "Collect official final scores and evaluate stored predictions"),
    ("Weekly performance report", "17 13 * * 2", "/jobs/weekly_report?sport=NFL&wait=true", 1_200_000,
     "Compute live metrics, calibration and optimisation proposals"),
    ("Monthly retraining check", "11 14 2 * *", "/jobs/monthly_retrain_check?sport=NFL&wait=true", 7_200_000,
     "Train a shadow challenger; promote only on significant out-of-sample improvement"),
    ("Integration health check", "3 */6 * * *", "/integrations/test", 600_000,
     "Re-test every provider connection"),
]


def http_node(name, path, timeout, x, y):
    return {
        "parameters": {
            "method": "POST",
            "url": f"{ENGINE}{path}",
            "authentication": "genericCredentialType",
            "genericAuthType": "httpHeaderAuth",
            "options": {"timeout": timeout},
        },
        "name": name,
        "type": "n8n-nodes-base.httpRequest",
        "typeVersion": 4.2,
        "position": [x, y],
        "credentials": {"httpHeaderAuth": {"id": "REPLACE_WITH_CREDENTIAL_ID", "name": "Sports Engine API Key"}},
    }


def schedules() -> dict:
    nodes, conns = [], {}
    for i, (name, cron, path, timeout, desc) in enumerate(JOBS):
        y = 200 + i * 160
        trig = f"⏰ {name}"
        call = f"Run: {name}"
        nodes.append({"parameters": {"rule": {"interval": [{"field": "cronExpression", "expression": cron}]}},
                      "name": trig, "type": "n8n-nodes-base.scheduleTrigger", "typeVersion": 1.2, "position": [200, y],
                      "notes": f"{desc} (cron {cron}, UTC)"})
        nodes.append(http_node(call, path, timeout, 480, y))
        conns[trig] = {"main": [[{"node": call, "type": "main", "index": 0}]]}
    return {"name": "Sports Intelligence — scheduled jobs", "nodes": nodes, "connections": conns, "active": False,
            "settings": {"executionOrder": "v1", "timezone": "UTC", "errorWorkflow": "REPLACE_WITH_ERROR_WORKFLOW_ID"}}


def alerts() -> dict:
    nodes = [
        {"parameters": {}, "name": "On workflow error", "type": "n8n-nodes-base.errorTrigger", "typeVersion": 1, "position": [200, 200]},
        {"parameters": {"fromEmail": "alerts@example.com", "toEmail": "you@example.com",
                        "subject": "=Sports engine job failed: {{ $json.workflow.name }}",
                        "emailFormat": "text",
                        "text": "=Node: {{ $json.execution.lastNodeExecuted }}\nError: {{ $json.execution.error.message }}\nExecution: {{ $json.execution.url }}"},
         "name": "Email alert", "type": "n8n-nodes-base.emailSend", "typeVersion": 2.1, "position": [480, 200],
         "credentials": {"smtp": {"id": "REPLACE_WITH_SMTP_CREDENTIAL_ID", "name": "SMTP"}}},
        {"parameters": {"rule": {"interval": [{"field": "cronExpression", "expression": "33 * * * *"}]}},
         "name": "Hourly API check", "type": "n8n-nodes-base.scheduleTrigger", "typeVersion": 1.2, "position": [200, 420]},
        {"parameters": {"method": "GET", "url": f"{ENGINE}/integrations", "authentication": "genericCredentialType",
                        "genericAuthType": "httpHeaderAuth", "options": {"timeout": 60000}},
         "name": "Get integrations", "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.2, "position": [480, 420],
         "credentials": {"httpHeaderAuth": {"id": "REPLACE_WITH_CREDENTIAL_ID", "name": "Sports Engine API Key"}}},
        {"parameters": {"conditions": {"options": {"caseSensitive": True, "typeValidation": "loose"},
                                       "conditions": [{"leftValue": "={{ $json.providers.filter(p => p.configured && p.status === 'failing').length }}",
                                                       "rightValue": 0, "operator": {"type": "number", "operation": "gt"}}],
                                       "combinator": "and"}},
         "name": "Any provider failing?", "type": "n8n-nodes-base.if", "typeVersion": 2, "position": [720, 420]},
        {"parameters": {"fromEmail": "alerts@example.com", "toEmail": "you@example.com", "subject": "Sports engine: data provider failing",
                        "emailFormat": "text",
                        "text": "={{ $json.providers.filter(p => p.configured && p.status === 'failing').map(p => p.name + ': ' + p.last_error).join('\\n') }}"},
         "name": "Email provider alert", "type": "n8n-nodes-base.emailSend", "typeVersion": 2.1, "position": [960, 400],
         "credentials": {"smtp": {"id": "REPLACE_WITH_SMTP_CREDENTIAL_ID", "name": "SMTP"}}},
    ]
    conns = {"On workflow error": {"main": [[{"node": "Email alert", "type": "main", "index": 0}]]},
             "Hourly API check": {"main": [[{"node": "Get integrations", "type": "main", "index": 0}]]},
             "Get integrations": {"main": [[{"node": "Any provider failing?", "type": "main", "index": 0}]]},
             "Any provider failing?": {"main": [[{"node": "Email provider alert", "type": "main", "index": 0}], []]}}
    return {"name": "Sports Intelligence — failure alerts", "nodes": nodes, "connections": conns, "active": False,
            "settings": {"executionOrder": "v1", "timezone": "UTC"}}


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    (OUT / "scheduled_jobs.json").write_text(json.dumps(schedules(), indent=2, ensure_ascii=False))
    (OUT / "failure_alerts.json").write_text(json.dumps(alerts(), indent=2, ensure_ascii=False))
    print("wrote", sorted(p.name for p in OUT.glob("*.json")))
