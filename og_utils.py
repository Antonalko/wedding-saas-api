import html
from typing import Optional


def build_absolute_url(base_url: str, path_or_url: Optional[str]) -> str:
    if not path_or_url:
        return ""
    if path_or_url.startswith(("http://", "https://")):
        return path_or_url
    return f"{base_url.rstrip('/')}/{path_or_url.lstrip('/')}"


def render_og_html(
    title: str,
    description: str,
    page_url: str,
    image_url: Optional[str] = None,
) -> str:
    safe_title = html.escape(title or "Свадебное приглашение", quote=True)
    safe_desc = html.escape((description or "")[:200], quote=True)
    safe_url = html.escape(page_url, quote=True)
    safe_image = html.escape(image_url, quote=True) if image_url else ""

    image_meta = (
        f'<meta property="og:image" content="{safe_image}" />\n'
        f'    <meta property="twitter:image" content="{safe_image}" />'
        if safe_image
        else ""
    )

    return f"""<!doctype html>
<html lang="ru">
  <head>
    <meta charset="UTF-8" />
    <title>{safe_title}</title>
    <meta name="description" content="{safe_desc}" />
    <meta property="og:type" content="website" />
    <meta property="og:site_name" content="WeddingSaaS" />
    <meta property="og:title" content="{safe_title}" />
    <meta property="og:description" content="{safe_desc}" />
    <meta property="og:url" content="{safe_url}" />
    {image_meta}
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="{safe_title}" />
    <meta name="twitter:description" content="{safe_desc}" />
  </head>
  <body>
    <p>{safe_title}</p>
  </body>
</html>"""