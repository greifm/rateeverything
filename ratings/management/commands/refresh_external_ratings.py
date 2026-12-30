import time

from django.core.management.base import BaseCommand

from ratings import providers
from ratings.models import Item


class Command(BaseCommand):
    help = (
        'Refresh stored provider ratings for items whose provider exposes a '
        'queryable external rating.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--delay',
            type=float,
            default=0.25,
            help=(
                'Seconds to wait between provider requests (default: 0.25).'
            ),
        )

    def handle(self, *args, **options):
        items = (
            Item.objects.filter(
                is_deleted=False,
                subject__is_deleted=False,
            )
            .exclude(external_id='')
            .select_related('subject')
        )
        candidates = []
        for item in items:
            spec = providers.provider_spec(item.subject)
            if (
                spec is not None
                and spec.external_rating is not None
                and spec.external_rating.endpoint
            ):
                candidates.append(item)

        updated = 0
        unchanged = 0
        failed = 0
        delay = max(0.0, float(options['delay'] or 0))
        for index, item in enumerate(candidates):
            try:
                rating = providers.fetch_external_rating(
                    item.subject, item.external_id
                )
            except providers.ProviderError as error:
                failed += 1
                self.stderr.write(
                    f'{item.name} ({item.pk}): {error}'
                )
            else:
                if rating != item.external_rating:
                    Item.objects.filter(pk=item.pk).update(
                        external_rating=rating
                    )
                    updated += 1
                else:
                    unchanged += 1
            if delay and index < len(candidates) - 1:
                time.sleep(delay)

        self.stdout.write(
            'External ratings refreshed: '
            f'{updated} updated, {unchanged} unchanged, {failed} failed.'
        )
