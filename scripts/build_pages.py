"""Build the public QueviFlow walkthrough from the app's landing assets."""

from html import escape
import os
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import urlsplit


DESKTOP_VERSION = "0.4.1"


def replace_section(html: str, name: str, markup: str) -> str:
    pattern = rf"<!-- {name}:start -->.*?<!-- {name}:end -->"
    result, replaced = re.subn(pattern, lambda _: markup.strip(), html, flags=re.DOTALL)
    if replaced != 1:
        raise ValueError(f"Expected one {name} section in the landing template")
    return result


def build(destination: Path, repository_url: str) -> None:
    root = Path(__file__).resolve().parents[1]
    public = root / "apps" / "web" / "public"
    landing = public / "landing"

    html = (landing / "index.html").read_text(encoding="utf-8")
    has_checkout = False
    for period in ("month", "year"):
        link = os.getenv(f"QUEFLOW_YOOKASSA_{period.upper()}_URL", "").strip()
        if not link:
            continue
        parsed = urlsplit(link)
        if (parsed.scheme != "https" or parsed.hostname not in {"yookassa.ru", "yoomoney.ru"}
                or parsed.username or parsed.password or parsed.port not in (443, None) or parsed.path in ("", "/")):
            raise ValueError(f"Expected a hosted YooKassa checkout URL for the {period} plan")
        marker = f'name="billing-period" value="{period}"'
        html = html.replace(marker, f'{marker} data-checkout="{escape(link, quote=True)}"', 1)
        has_checkout = True
    if has_checkout:
        html = replace_section(html, "public-plus-action", """
        <button type="button" class="m-btn" id="pr-order-open" aria-haspopup="dialog"><span class="m-btn__label" data-en="Buy Plus">Оплатить тариф</span></button>
        """)
    html = replace_section(html, "public-demo-caption", """
        <figcaption class="cv-caption" data-en="Preview of the next release">Демо следующей версии</figcaption>
    """)
    installer = f"{repository_url}/releases/download/v{DESKTOP_VERSION}/QueviFlow-{DESKTOP_VERSION}"
    html = replace_section(html, "public-install-heading", """
    <div class="m-notch"><h2 class="m-text-2" data-8b-motion="stretch"><span data-en="Install">Установите</span><br><span data-en="QueviFlow">QueviFlow</span></h2></div>
    """)
    html = replace_section(html, "public-install", f"""
    <div class="ct-downloads">
      <p class="ct-lead m-text-5" data-en="Download QueviFlow for your computer. The app opens in its own window and lets you work on tasks offline.">Скачайте QueviFlow для&nbsp;своего компьютера. Приложение открывается в&nbsp;отдельном окне и&nbsp;позволяет работать с&nbsp;задачами без&nbsp;интернета.</p>
      <div class="ct-platforms">
        <a class="m-btn" href="{installer}-win-x64.exe" aria-label="Скачать для&nbsp;Windows (x64)" data-en-label="Download for Windows (x64)"><span class="m-btn__label">Windows (x64)</span></a>
        <a class="m-btn" href="{installer}-mac-arm64.dmg" aria-label="Скачать для&nbsp;macOS (Apple Silicon)" data-en-label="Download for macOS (Apple Silicon)"><span class="m-btn__label">macOS · Apple Silicon</span></a>
        <a class="m-btn" href="{installer}-mac-x64.dmg" aria-label="Скачать для&nbsp;macOS (Intel)" data-en-label="Download for macOS (Intel)"><span class="m-btn__label">macOS · Intel</span></a>
      </div>
    </div>
    """)
    html = replace_section(html, "public-install-links", f"""
    <nav class="ct-install-links" aria-label="Материалы для&nbsp;установки" data-en-label="Installation resources">
      <a href="{repository_url}/blob/main/docs/INSTALL.ru.md#настольное-приложение" data-en-href="{repository_url}/blob/main/docs/INSTALL.md#desktop-app">
        <span data-en="Installation guide">Инструкция по&nbsp;установке</span><span aria-hidden="true">↗</span>
      </a>
      <a href="{installer}.zip"><span data-en="Docker Compose bundle">Архив для&nbsp;Docker Compose</span><span aria-hidden="true">↓</span></a>
    </nav>
    """)
    html = replace_section(html, "public-footer", """
    <nav aria-label="Нижняя навигация" data-en-label="Footer navigation">
      <a href="#main" data-en="Back to top">Наверх</a>
      <a href="#pricing" data-en="Pricing">Тарифы</a>
      <a href="#contact" data-en="Install QueviFlow">Установите QueviFlow</a>
    </nav>
    """)
    html = html.replace("</head>", """<style>
      #curve .cv-caption { margin-top: 8px; color: var(--color-9); font-size: .75rem; text-align: center; }
      #contact .ct-body:has(.ct-downloads) { align-items: start; }
      #contact .ct-downloads { display: grid; width: min(100%, 28rem); gap: 16px; }
      #contact .ct-downloads .ct-lead { width: 100%; max-width: none; text-align: justify; text-wrap: pretty; }
      #contact .ct-platforms { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
      #contact .ct-platforms .m-btn {
        padding-inline: 12px; border: 1px solid var(--color-1); text-align: center;
        background: var(--color-4); color: var(--color-1);
      }
      #contact .ct-platforms .m-btn:nth-child(2) { background: var(--color-2); }
      #contact .ct-platforms .m-btn:nth-child(3) { background: var(--color-1); color: var(--color-3); }
      #contact .ct-platforms .m-btn__label { font-size: 12px; }
      #contact .ct-install-links { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 16px; }
      #contact .ct-install-links a {
        display: flex; justify-content: space-between; align-items: baseline; gap: 8px;
        border-top: 1px solid currentColor; padding-block: 10px 0;
        text-decoration: none; font-size: .875rem;
      }
      #contact .ct-install-links a:hover span:first-child { text-decoration: underline; text-underline-offset: .2em; }
      @media (min-width: 1024px) {
        #contact .ct-body:has(.ct-downloads) .ct-side { translate: var(--ct-notch-run) 0; }
      }
      @media (max-width: 460px) {
        #contact .ct-install-links { grid-template-columns: 1fr; row-gap: 8px; }
      }
    </style></head>""", 1)
    html = html.replace("../queflow-mark.png", "queflow-mark.png")
    html = html.replace('href="../auth?mode=signup"', 'href="#contact"')
    html = html.replace('href="../auth"', 'href="#contact"')
    html = html.replace('data-en="Sign in">Войти', 'data-en="Install">Установить')
    if "../auth" in html or "localhost" in html:
        raise ValueError("The public landing still links to a local app route")

    destination.mkdir(parents=True, exist_ok=True)
    for asset in landing.iterdir():
        if asset.is_file() and asset.name != "index.html":
            shutil.copyfile(asset, destination / asset.name)
    shutil.copyfile(public / "queflow-mark.png", destination / "queflow-mark.png")
    shutil.copyfile(root / "LICENSE", destination / "LICENSE.txt")
    (destination / "index.html").write_text(html, encoding="utf-8")
    (destination / ".nojekyll").touch()


if __name__ == "__main__":
    build(Path(sys.argv[1]), sys.argv[2].rstrip("/"))
