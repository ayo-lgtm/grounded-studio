"""Open a private, single-export dashboard in the operator's browser."""
import json
import webbrowser
from urllib.parse import urlsplit


def main():
    import boto3
    client = boto3.client("lambda", region_name="us-east-2")
    response = client.invoke(FunctionName="grounded-studio-director", Payload=b'{"action":"session"}')
    if response.get("FunctionError"):
        raise RuntimeError("Unable to open studio session")
    url = json.loads(response["Payload"].read())
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname.endswith(".s3.us-east-2.amazonaws.com"):
        raise RuntimeError("Unexpected studio origin")
    if not webbrowser.open(url):
        raise RuntimeError("No browser available on this workstation")


if __name__ == "__main__":
    main()
