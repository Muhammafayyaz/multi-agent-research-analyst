# API Usage Examples

Base URL: `http://localhost:8000`

## 1. Submit a Research Job (`curl`)

```bash
curl -X POST http://localhost:8000/research \
  -H "Content-Type: application/json" \
  -d '{"topic": "AI in Healthcare", "max_iterations": 2}'
```

Response (`202 Accepted`):
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending",
  "status_url": "/research/550e8400-e29b-41d4-a716-446655440000",
  "stream_url": "/research/550e8400-e29b-41d4-a716-446655440000/stream"
}
```

## 2. Poll Job Status (`python` + `requests`)

```python
import time
import requests

base = "http://localhost:8000"
resp = requests.post(f"{base}/research", json={"topic": "Quantum Computing", "max_iterations": 2})
resp.raise_for_status()
job_id = resp.json()["job_id"]

while True:
    status_resp = requests.get(f"{base}/research/{job_id}").json()
    if status_resp["status"] in ("completed", "failed"):
        print(status_resp["report"])
        break
    time.sleep(2)
```

## 3. Stream Progress via SSE (`JavaScript`)

```javascript
const jobId = "550e8400-e29b-41d4-a716-446655440000";
const source = new EventSource(`http://localhost:8000/research/${jobId}/stream`);

source.addEventListener("job_started", (e) => console.log("Started:", JSON.parse(e.data)));
source.addEventListener("node_completed", (e) => console.log("Node:", JSON.parse(e.data)));
source.addEventListener("job_completed", (e) => {
  console.log("Completed:", JSON.parse(e.data));
  source.close();
});
source.addEventListener("job_failed", (e) => {
  console.error("Failed:", JSON.parse(e.data));
  source.close();
});
```
