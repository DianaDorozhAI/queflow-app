"""Build the public QueviFlow walkthrough from the app's landing assets."""

from pathlib import Path
import re
import shutil
import sys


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
    installer = f"{repository_url}/releases/download/v{DESKTOP_VERSION}/QueviFlow-{DESKTOP_VERSION}"
    html = replace_section(html, "public-install", f"""
    <div class="m-notch"><h2 class="m-text-2" data-8b-motion="stretch"><span data-en="Install">Установите</span><br><span data-en="QueviFlow">QueviFlow</span></h2></div>
    <div class="ct-body l-panel__body ct-downloads">
      <p class="ct-lead m-text-5" data-en="Choose an installer for your computer. QueviFlow opens in its own window, and tasks and CRM work offline.">Выберите установщик для&nbsp;своего компьютера. QueviFlow открывается в&nbsp;отдельном окне, задачи и&nbsp;CRM работают без&nbsp;интернета.</p>
      <div class="ct-actions">
        <a class="m-btn" href="{installer}-win-x64.exe"><span class="m-btn__label" data-en="Download for Windows (x64)">Скачать для&nbsp;Windows (x64)</span></a>
        <a class="m-btn" href="{installer}-mac-arm64.dmg"><span class="m-btn__label" data-en="Download for macOS (Apple Silicon)">Скачать для&nbsp;macOS (Apple Silicon)</span></a>
        <a class="m-btn" href="{installer}-mac-x64.dmg"><span class="m-btn__label" data-en="Download for macOS (Intel)">Скачать для&nbsp;macOS (Intel)</span></a>
      </div>
      <p class="m-text" data-en="Mac requires macOS 13 or later. To check your processor, go to the Apple menu → About This Mac.">Для&nbsp;Mac нужна macOS 13 или&nbsp;новее. Тип процессора указан в&nbsp;меню Apple → «Об&nbsp;этом Mac».</p>
      <p class="m-text"><a href="{repository_url}/blob/main/docs/INSTALL.ru.md#настольное-приложение" data-en-href="{repository_url}/blob/main/docs/INSTALL.md#desktop-app" data-en="Desktop installation guide">Инструкция по&nbsp;установке</a> <span aria-hidden="true">·</span> <a href="{installer}.zip" data-en="Download the Docker Compose bundle">Скачать архив для&nbsp;Docker Compose</a></p>
    </div>
    """)
    html = replace_section(html, "public-footer", """
    <nav aria-label="Нижняя навигация" data-en-label="Footer navigation">
      <a href="#coaches" data-en="Example task with review">Пример задачи с&nbsp;проверкой</a>
      <a href="#disciplines" data-en="Tools for your team">Рабочие инструменты</a>
      <a href="#app" data-en="Inside QueviFlow">Загляните в&nbsp;QueviFlow</a>
      <a href="#faq" data-en="Before you start">Перед стартом</a>
      <a href="#contact" data-en="Install QueviFlow">Установите QueviFlow</a>
    </nav>
    """)
    html = html.replace("</head>", """<style>
      #contact .ct-downloads { grid-template-columns: minmax(0, 1fr); gap: 14px; padding-bottom: clamp(24px, 4vw, 48px); }
      #contact .ct-downloads .ct-lead { max-width: 57ch; }
      #contact .ct-downloads .ct-actions { margin-block: 8px; }
      #contact .ct-downloads .m-btn { max-width: 100%; }
      #contact .ct-downloads .m-btn__label { white-space: normal; }
      #contact .ct-downloads a:not(.m-btn) { text-decoration: underline; text-underline-offset: .2em; }
    </style></head>""", 1)
    html = html.replace("../queflow-mark.png", "queflow-mark.png")
    html = html.replace('href="../auth?mode=signup"', 'href="#contact"')
    html = html.replace('href="../auth"', 'href="#contact"')
    html = html.replace('data-en="Sign in">Войти', 'data-en="Install">Установить')
    html = html.replace(
        'data-en="Create a workspace">Создать рабочее пространство',
        'data-en="Choose a download">Выбрать установщик',
    )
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
