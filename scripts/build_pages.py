"""Build the public Queflow walkthrough from the app's landing assets."""

from pathlib import Path
import shutil
import sys


def build(destination: Path, repository_url: str) -> None:
    root = Path(__file__).resolve().parents[1]
    public = root / "apps" / "web" / "public"
    landing = public / "landing"

    html = (landing / "index.html").read_text(encoding="utf-8")
    install_url = f"{repository_url}/blob/main/README.ru.md#установка"
    html = html.replace("../queflow-mark.png", "queflow-mark.png")
    html = html.replace('href="../auth?mode=signup"', f'href="{repository_url}/releases/latest"')
    english_install_url = f"{repository_url}/blob/main/README.md#install-locally"
    html = html.replace(
        'href="../auth"', f'href="{install_url}" data-en-href="{english_install_url}"'
    )
    html = html.replace('data-en="Sign in">Войти', 'data-en="Installation">Установка')
    html = html.replace('data-en="Sign in">Вход', 'data-en="Installation">Установка')
    html = html.replace(
        'data-en="Create a workspace">Создать рабочее пространство',
        'data-en="Download Queflow">Скачать Queflow',
    )
    html = html.replace('data-en="Create your">Создайте', 'data-en="Install">Установите').replace(
        'data-en="first task">первую задачу', 'data-en="Queflow">Queflow',
    )
    html = html.replace(
        'data-en="Create a workspace and choose a task with a result you can easily verify.">'
        'Начните с&nbsp;рабочей области и&nbsp;выберите задачу, результат которой легко проверить.',
        'data-en="Run the app and its API locally with Docker Compose.">'
        'Запустите приложение и&nbsp;API на&nbsp;своём компьютере через Docker Compose.',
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
