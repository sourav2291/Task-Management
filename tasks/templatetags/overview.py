from django import template

from employees.analytics import organisation_overview

register = template.Library()
register.simple_tag(organisation_overview)
