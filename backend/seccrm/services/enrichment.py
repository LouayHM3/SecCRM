import ipaddress
import re

IP_PATTERN = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
DOMAIN_PATTERN = re.compile(
    r"(?<![@\w-])(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+"
    r"[a-zA-Z]{2,63}(?![\w-])"
)


def extract_indicators(text: str) -> dict[str, list[str]]:
    ips = set()
    for candidate in IP_PATTERN.findall(text):
        try:
            ips.add(str(ipaddress.ip_address(candidate)))
        except ValueError:
            continue
    domains = set(DOMAIN_PATTERN.findall(text))
    return {"ips": sorted(ips), "domains": sorted(domain.lower() for domain in domains)}
