from django import template
from django.utils.html import json_script

from portal.widget import widget_data

register = template.Library()


@register.simple_tag(takes_context=True)
def app_widget_data(context):
    """<script type="application/json" id="app-widget-data"> for the phone app's home-screen widget."""
    request = context.get("request")
    if request is None:
        return ""
    return json_script(widget_data(request), "app-widget-data")
