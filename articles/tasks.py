from celery import shared_task

from articles.icon_cache import refresh_source_icons


@shared_task(name="articles.refresh_source_icons", ignore_result=True)
def refresh_icons():
    return refresh_source_icons()
