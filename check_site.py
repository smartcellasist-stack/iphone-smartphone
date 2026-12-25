#!/usr/bin/env python3
"""
Checklist diário do site iphonesmartphone.com.br
Roda sozinho via GitHub Actions. Se achar problema, abre uma Issue no repo.
"""

import os
import re
import socket
import ssl
import sys
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

SITE_URL = os.environ.get("SITE_URL", "https://iphonesmartphone.com.br")
DOMAIN = SITE_URL.replace("https://", "").replace("http://", "").strip("/")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
GITHUB_REPO = os.environ.get("GITHUB_REPOSITORY")  # ex: usuario/repo, já vem pronto no Actions
SSL_WARNING_DAYS = 15

AFFILIATE_PATTERNS = ["amazon.", "amzn.to", "shopee.", "mercadolivre.", "produto.mercadolivre"]

problems = []
ok_items = []


def check_site_up():
    try:
        r = requests.get(SITE_URL, timeout=15)
        if r.status_code == 200:
            ok_items.append("Site respondeu com status 200.")
            return r.text
        else:
            problems.append(f"Site respondeu com status {r.status_code} em vez de 200.")
            return None
    except requests.RequestException as e:
        problems.append(f"Site fora do ar ou inacessível: {e}")
        return None


def check_ssl():
    try:
        ctx = ssl.create_default_context()
        with ctx.wrap_socket(socket.socket(), server_hostname=DOMAIN) as s:
            s.settimeout(10)
            s.connect((DOMAIN, 443))
            cert = s.getpeercert()
        expire_str = cert["notAfter"]
        expire_date = datetime.strptime(expire_str, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        days_left = (expire_date - datetime.now(timezone.utc)).days
        if days_left < SSL_WARNING_DAYS:
            problems.append(f"Certificado SSL vence em {days_left} dias ({expire_date.date()}).")
        else:
            ok_items.append(f"SSL válido por mais {days_left} dias.")
    except Exception as e:
        problems.append(f"Não consegui checar o SSL: {e}")


def check_dns():
    try:
        ip = socket.gethostbyname(DOMAIN)
        ok_items.append(f"DNS resolvendo normalmente para {ip}.")
    except Exception as e:
        problems.append(f"DNS não está resolvendo: {e}")


def check_ads_txt():
    try:
        r = requests.get(f"{SITE_URL}/ads.txt", timeout=10)
        if r.status_code == 200 and "pub-" in r.text:
            ok_items.append("ads.txt no ar e com conteúdo válido.")
        else:
            problems.append(f"ads.txt com problema (status {r.status_code}).")
    except requests.RequestException as e:
        problems.append(f"Não consegui acessar o ads.txt: {e}")


def check_affiliate_links(html):
    if not html:
        return
    soup = BeautifulSoup(html, "html.parser")
    links = {a["href"] for a in soup.find_all("a", href=True)}
    affiliate_links = [l for l in links if any(p in l for p in AFFILIATE_PATTERNS)]
    broken = []
    blocked = []
    for link in affiliate_links[:30]:  # limite pra não demorar demais
        try:
            r = requests.head(link, timeout=10, allow_redirects=True)
            if r.status_code >= 400:
                # A Amazon bloqueia robôs de checagem (403/429/503), inclusive
                # no endereço principal sem afiliado. Isso é bloqueio ao robô,
                # não link quebrado: não abrir Issue por esse motivo.
                is_amazon = "amazon." in link or "amzn.to" in link
                if is_amazon and r.status_code in (403, 429, 503):
                    blocked.append(f"{link} (status {r.status_code})")
                else:
                    broken.append(f"{link} (status {r.status_code})")
        except requests.RequestException:
            broken.append(f"{link} (sem resposta)")
    if blocked:
        ok_items.append(
            f"{len(blocked)} links da Amazon retornaram bloqueio ao robô de checagem "
            "(403/429/503) e foram ignorados: a Amazon bloqueia robôs, isso não "
            "significa link quebrado para quem visita o site."
        )
    if broken:
        problems.append("Links de afiliado quebrados na home:\n- " + "\n- ".join(broken))
    else:
        ok_items.append(f"{len(affiliate_links)} links de afiliado checados na home, nenhum quebrado.")


def open_github_issue(body):
    if not GITHUB_TOKEN or not GITHUB_REPO:
        print("Sem token/repo do GitHub — pulando abertura de Issue.")
        return
    url = f"https://api.github.com/repos/{GITHUB_REPO}/issues"
    headers = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}
    data = {
        "title": f"[Checklist diário] Problema encontrado - {datetime.now().date()}",
        "body": body,
        "labels": ["checklist-automatico"],
    }
    r = requests.post(url, headers=headers, json=data, timeout=15)
    if r.status_code >= 300:
        print(f"Falha ao abrir Issue: {r.status_code} {r.text}")


def write_log():
    os.makedirs("status", exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    path = f"status/{today}.md"
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# Checklist diário - {today}\n\n")
        f.write("## OK\n")
        for item in ok_items:
            f.write(f"- {item}\n")
        f.write("\n## Problemas\n")
        if problems:
            for item in problems:
                f.write(f"- {item}\n")
        else:
            f.write("- Nenhum problema encontrado.\n")
    print(f"Log salvo em {path}")


def main():
    html = check_site_up()
    check_ssl()
    check_dns()
    check_ads_txt()
    check_affiliate_links(html)
    write_log()

    if problems:
        body = "A checagem diária encontrou os seguintes problemas:\n\n" + "\n\n".join(problems)
        open_github_issue(body)
        print("PROBLEMAS ENCONTRADOS:")
        print(body)
        sys.exit(1)  # marca o workflow como "failed" pra ficar visível
    else:
        print("Tudo certo, nenhum problema encontrado.")


if __name__ == "__main__":
    main()
