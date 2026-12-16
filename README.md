# FrostGuard AI: deploy steps

Region: `us-east-1`. Expected spend: under $2 of your $200 credits.

## 0. Install (once, macOS)
```bash
brew install awscli aws-sam-cli
```

## 1. Credentials
In the AWS console, go to IAM, create a user (not root) with `AdministratorAccess`, and create an access key for it.
```bash
aws configure          # key, secret, region us-east-1, output json
aws sts get-caller-identity
```

## 2. Budget alerts at $10 / $50 / $100 (credits excluded, so real usage shows)
Replace `YOUR_EMAIL@example.com` in `budget/notifications.json`, then run:
```bash
aws budgets create-budget --account-id $(aws sts get-caller-identity --query Account --output text) --budget file://budget/budget.json --notifications-with-subscribers file://budget/notifications.json
```

## 3. Check that Bedrock Nova Micro works
```bash
aws bedrock-runtime converse --region us-east-1 --model-id us.amazon.nova-micro-v1:0 --messages '[{"role":"user","content":[{"text":"Say OK"}]}]' --query 'output.message.content[0].text'
```
If you get `AccessDeniedException`, open Bedrock console → Model access → enable **Amazon Nova Micro**, then retry.

## 4. Test locally (no AWS needed)
```bash
python3 tests/test_frost.py
```

## 5. Deploy
```bash
sam deploy --guided --stack-name frostguard --region us-east-1 --capabilities CAPABILITY_IAM
```
Answers: confirm changes `N`, allow role creation `Y`, disable rollback `N`, "ApiFunction has no authentication… OK?" `y` (for each route), save config `Y`.
Copy the `DashboardUrl` output. Later deploys only need `sam deploy`.

## 6. Demo
Open `DashboardUrl`, enter 141001, choose potato and Hindi, tick **Simulate cold wave**, and click Check. You should see a HIGH score, the Nova Micro advisory and Hindi audio.

Click **India risk map** (top right) to see a heat map of tonight's frost risk for about 100 places across India. Tick **Simulate cold wave** there too, and click any place in the list or on the map to see its details.

Or test from the terminal:
```bash
curl "DASHBOARD_URL/risk?pincode=141001&crop=potato&lang=hi&simulate=true"
```

## 7. Alerts end to end
1. On the dashboard, register with your email, then click **Confirm subscription** in the AWS email.
2. Fire the scheduled engine with simulated cold:
```bash
sam remote invoke RiskEngineFunction --stack-name frostguard --event '{"simulate": true}'
```
You receive the alert email with a "Listen" audio link. The real schedule runs daily at 16:00 and 19:00 IST. It sends each pincode, crop and language group one alert per severity level per night.

### SMS (optional; email is free)
- New accounts are in the SNS SMS sandbox. Go to SNS console → Text messaging → Sandbox destination phone numbers, and add and verify your number.
- Keep the default account SMS spend limit ($1/month) as a hard cap.
- Delivery to Indian numbers can fail without TRAI DLT sender registration. For the judges, show email plus the dashboard audio.

## 8. Watch the logs
```bash
sam logs --stack-name frostguard --tail
```

## 9. Teardown after judging
```bash
aws s3 rm s3://$(aws cloudformation describe-stacks --stack-name frostguard --query "Stacks[0].Outputs[?OutputKey=='AudioBucketName'].OutputValue" --output text) --recursive
```
```bash
sam delete --stack-name frostguard
```

## Cost guardrails built in
- No hourly resources: Lambda, an HTTP API, on-demand DynamoDB, S3, SNS and EventBridge only. No RDS, EC2, NAT or OpenSearch.
- API throttled to 5 req/s (burst 10), so a leaked URL can't run up Bedrock or Polly costs.
- Bedrock and Polly run once per (night, pincode, crop, language). Results are cached in DynamoDB with a 7-day TTL, and repeat dashboard clicks cost $0.
- MP3s auto-delete after 7 days, and logs are kept 7 days.
- Nova Micro costs about $0.00003 per advisory, and Polly neural about $0.004 per Hindi advisory.
- The India map makes one Open-Meteo request for all places and caches it for 3 hours.
- If Bedrock is unavailable, advisories use a vetted template. Hindi and English templates are built in; other languages are translated by Amazon Translate (about $0.003 each).

## Files
| File | Purpose |
|---|---|
| `template.yaml` | SAM stack: DynamoDB, S3, SNS, HTTP API, 2 Lambdas, schedule |
| `src/frost.py` | Deterministic frost risk model (T_g, dew-point depression, tiers) |
| `src/weather.py` | Open-Meteo forecast, pincode geocoding, cold-wave simulation |
| `src/advisory.py` | Nova Micro advisory (template fallback) and Polly MP3 to S3 |
| `src/pipeline.py` | Assess pincode and cached advisory generation |
| `src/risk_engine.py` | Scheduled scan, cooldown, email/SMS dispatch |
| `src/api.py` | Dashboard, `/map`, `/map-data`, `/risk`, `/register`, `/a/…` audio redirect |
| `src/dashboard.html` | Web UI with simulate toggle, chart, audio player and cost telemetry |
| `src/india_map.py` | Nationwide risk for about 100 places, cached 3 h |
| `src/map.html` | India heat map page (`/map`) |
