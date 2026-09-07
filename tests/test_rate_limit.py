
import httpx
import asyncio
 
BASE_URL = "http://localhost:8000"
 
async def test_rate_limiting():
    print("\n🚀 Sending 65 rapid requests to trigger rate limit...\n")
 
    results = {"success": 0, "rate_limited": 0}
    rate_limited_at = None
 
    async with httpx.AsyncClient() as client:
        for i in range(1, 66):
            try:
                # Hit a real API endpoint (not /health which is exempt)
                resp = await client.get(f"{BASE_URL}/api/v1/auth/me")
                remaining = resp.headers.get("X-RateLimit-Remaining", "N/A")
 
                if resp.status_code in (200, 401, 403):
                    results["success"] += 1
                    print(f"  Request {i:02d} → ✅ {resp.status_code}      | Remaining: {remaining}")
 
                elif resp.status_code == 429:
                    results["rate_limited"] += 1
                    if rate_limited_at is None:
                        rate_limited_at = i
                    print(f"  Request {i:02d} → 🚫 429 BLOCKED | {resp.json()['detail']}")
 
            except Exception as e:
                print(f"  Request {i:02d} → ❌ Error: {e}")
 
    print(f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 RESULTS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  ✅ Allowed (200/401): {results['success']}
  🚫 Rate limited (429): {results['rate_limited']}
  🔒 Blocked from req:  #{rate_limited_at}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    """)
 
if __name__ == "__main__":
    asyncio.run(test_rate_limiting())