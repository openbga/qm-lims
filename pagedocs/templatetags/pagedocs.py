"""Shell hooks for the page documentation panel. See pagedocs/templates/pagedocs/*.html."""

import re
from urllib.parse import urlsplit

from django import template
from django.urls import Resolver404, resolve, reverse
from django.utils.http import urlencode

from pagedocs.markdown import label_text

register = template.Library()
register.filter("label_text", label_text, is_safe=True)


@register.filter(is_safe=True)
def laboratory_links(html):
    """Adjust links after rendering so cached help remains independent of the reader's lab."""
    from workspaces.schemas import active_lab

    lab = active_lab.get()
    if lab is None:
        return html

    def local(match):
        target = lab.url + match[1]
        try:
            resolve(urlsplit(target).path)
        except Resolver404:
            # Account and other shared pages stay at their normal URLs.
            return match[0]
        return f'href="{target}"'

    return re.sub(r'href="/([^"]*)"', local, html)


def _context(context):
    request = context.get("request")
    path = request.path if request else "/"
    return {
        "request": request,
        "endpoint": reverse("pagedocs:doc"),
        "full_url": f"{reverse('pagedocs:doc')}?{urlencode({'path': path})}",
    }


@register.inclusion_tag("pagedocs/head.html")
def pagedocs_head():
    """Stylesheet and the synchronous pre-paint state script; place in <head>."""
    return {}


@register.inclusion_tag("pagedocs/button.html", takes_context=True)
def pagedocs_button(context):
    """Top-bar toggle; place last inside the top bar's right-hand group."""
    return _context(context)


@register.inclusion_tag("pagedocs/panel.html", takes_context=True)
def pagedocs_panel(context):
    """The complementary panel and its script; place after the shell, before </body>."""
    return _context(context)
