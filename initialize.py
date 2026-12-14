"""One-time setup. No credentials in shell history, files or environment."""
import json
import subprocess
from provision import session

client = session.client("lambda")
dialog = 'text returned of (display dialog "Seismic Data Pipeline on AWS — Enter the existing PostgreSQL administrator password for database-1. It will be sent once over TLS to the source function." default answer "" with hidden answer buttons {"Cancel","Initialize"} default button "Initialize")'
password = subprocess.check_output(["osascript","-e",dialog],text=True).removesuffix("\n")
if not password:
    raise SystemExit("Cancelled")
response = client.invoke(FunctionName="quakeflow-source",Payload=json.dumps(
    dict(action="setup",password=password)).encode())
del password
result = json.load(response["Payload"])
if response.get("FunctionError"):
    msg = result.get("errorMessage","")
    print(result["errorType"],"authentication failed" if "password authentication failed" in msg else
          "TLS error" if "CERTIFICATE_VERIFY" in msg else "review source logs")
    raise SystemExit(1)
print(result)
