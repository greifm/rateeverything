from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError as DjangoValidationError

from . import providers, services
from .models import (
    MAX_BANDS_PER_VERSION,
    MAX_WEIGHT,
    MAX_SCALE_VALUE,
    Category,
    Item,
    RatingSystem,
    RatingSystemVersion,
    UserProfile,
)


class RegistrationForm(UserCreationForm):
    class Meta:
        model = get_user_model()
        fields = ('username',)
        labels = {'username': 'Username'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].help_text = (
            'This username is public. Choose one you are happy to display.'
        )


class ProfileForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ('country', 'state')
        labels = {
            'country': 'Country',
            'state': 'State / region (optional)',
        }
        help_texts = {
            'country': 'Private. Used only for your own profile.',
            'state': 'Private and optional. Never shown publicly.',
        }


class ItemNameForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = ('name',)
        labels = {'name': 'Name'}
        widgets = {'name': forms.TextInput(attrs={'maxlength': 200})}

    def __init__(self, *args, subject=None, **kwargs):
        self.subject = subject or getattr(kwargs.get('instance'), 'subject', None)
        super().__init__(*args, **kwargs)
        self.fields['name'].help_text = (
            'Unique for this subject. Add a qualifier to create a distinct item.'
        )

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if not name:
            raise forms.ValidationError('Name is required.')
        matches = Item.objects.filter(subject=self.subject, name__iexact=name)
        if self.instance.pk:
            matches = matches.exclude(pk=self.instance.pk)
        if matches.exists():
            raise forms.ValidationError(
                'An item with that name already exists for this subject.'
            )
        return name


class ItemSearchForm(forms.Form):
    query = forms.CharField(
        max_length=200,
        label='Search',
        widget=forms.TextInput(
            attrs={'placeholder': 'Search for an item…'}
        ),
    )

    def __init__(self, *args, subject=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.extra_field_names = []
        spec = providers.provider_spec(subject) if subject is not None else None
        if spec is None:
            return
        self.fields['query'].label = spec.query_label
        self.fields['query'].widget.attrs['placeholder'] = (
            spec.query_placeholder
        )
        for search_field in spec.search_fields:
            self.fields[search_field.name] = forms.CharField(
                max_length=search_field.max_length,
                required=search_field.required,
                label=search_field.label,
                widget=forms.TextInput(
                    attrs={'placeholder': search_field.placeholder}
                ),
            )
            self.extra_field_names.append(search_field.name)

    @property
    def extra_fields(self):
        return [self[name] for name in self.extra_field_names]

    def search_values(self):
        if not hasattr(self, 'cleaned_data'):
            return {}
        return {
            name: self.cleaned_data.get(name, '')
            for name in self.extra_field_names
        }


class ItemSelectForm(forms.Form):
    name = forms.CharField(max_length=200, label='Name')
    token = forms.CharField(
        max_length=4000,
        widget=forms.HiddenInput,
    )

    def __init__(self, *args, subject=None, **kwargs):
        self.subject = subject
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if not name:
            raise forms.ValidationError('Name is required.')
        return name

    def clean_token(self):
        if self.subject is None:
            raise forms.ValidationError(
                'Choose an item from the search results.'
            )
        try:
            self.selected_result = services.verify_item_result(
                self.cleaned_data['token'], self.subject
            )
        except DjangoValidationError as error:
            raise forms.ValidationError(error.messages[0])
        return self.cleaned_data['token']


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ('name', 'weight', 'description')
        labels = {
            'name': 'Category name',
            'weight': 'Weight',
            'description': 'Description (optional)',
        }
        widgets = {
            'name': forms.TextInput(attrs={'maxlength': 150}),
            'weight': forms.NumberInput(attrs={'min': 1, 'max': MAX_WEIGHT}),
            'description': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['name'].help_text = (
            'Shared with all users. Only you can edit or delete it. Others can copy it.'
        )
        self.fields['weight'].help_text = (
            f'Positive integer, default 1, maximum {MAX_WEIGHT}.'
        )

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if not name:
            raise forms.ValidationError('Category name is required.')
        return name

    def clean_weight(self):
        weight = self.cleaned_data['weight']
        if weight is None or weight < 1 or weight > MAX_WEIGHT:
            raise forms.ValidationError(
                f'Weight must be a positive integer up to {MAX_WEIGHT}.'
            )
        return weight


class BandForm(forms.Form):
    lower = forms.DecimalField(
        max_digits=21,
        decimal_places=2,
        min_value=Decimal('0'),
        required=True,
        label='Lower bound',
        widget=forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
    )
    upper = forms.DecimalField(
        max_digits=21,
        decimal_places=2,
        min_value=Decimal('0'),
        required=True,
        label='Upper bound',
        widget=forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
    )
    description = forms.CharField(
        required=True,
        label='Description',
        widget=forms.TextInput(attrs={'maxlength': 255}),
    )


BandFormSet = forms.formset_factory(
    BandForm, extra=2, can_delete=True, max_num=MAX_BANDS_PER_VERSION
)


class RatingSystemForm(forms.Form):
    name = forms.CharField(max_length=150, label='System name')
    max_value = forms.IntegerField(
        min_value=1,
        max_value=MAX_SCALE_VALUE,
        label='Maximum score',
        help_text=(
            'Any positive integer. 100, 10, 5, and 3 are encouraged. '
            'This cannot change after creation.'
        ),
    )
    kind = forms.ChoiceField(
        choices=RatingSystemVersion.Kind.choices,
        initial=RatingSystemVersion.Kind.RANGES,
        widget=forms.RadioSelect,
        label='Scale style',
    )
    description = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
        label='Description for the whole scale',
        help_text=(
            'Required for a description-only system. Should describe what the '
            'whole 0..max range means.'
        ),
    )

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        initial = dict(kwargs.get('initial') or {})
        if instance is not None:
            initial.setdefault('name', instance.name)
            initial.setdefault('max_value', instance.max_value)
            current = instance.current_version
            if current is not None:
                initial.setdefault('kind', current.kind)
                initial.setdefault('description', current.description)
        else:
            initial.setdefault('max_value', 100)
            initial.setdefault('kind', RatingSystemVersion.Kind.RANGES)
        kwargs['initial'] = initial
        super().__init__(*args, **kwargs)
        if instance is not None:
            self.fields['max_value'].disabled = True

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if not name:
            raise forms.ValidationError('System name is required.')
        return name

    def clean_max_value(self):
        value = self.cleaned_data['max_value']
        if self.instance is not None and value != self.instance.max_value:
            raise forms.ValidationError(
                'The maximum cannot be changed after creation.'
            )
        return value

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get('kind')
        description = (cleaned.get('description') or '').strip()
        if kind == RatingSystemVersion.Kind.DESCRIPTION:
            if not description:
                self.add_error(
                    'description', 'A description is required for a description-only system.'
                )
            cleaned['description'] = description
        elif kind == RatingSystemVersion.Kind.RANGES:
            cleaned['description'] = ''
        return cleaned


class RatingForm(forms.Form):
    rating_system = forms.ModelChoiceField(
        queryset=RatingSystem.objects.none(),
        empty_label=None,
        label='Rating system',
    )
    version = forms.ChoiceField(required=False, label='Version')
    score = forms.DecimalField(
        max_digits=21,
        decimal_places=2,
        min_value=Decimal('0'),
        label='Your score',
        widget=forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
    )

    def __init__(
        self,
        *args,
        user,
        item,
        category,
        initial_system=None,
        initial_version=None,
        **kwargs,
    ):
        self.user = user
        self.item = item
        self.category = category
        initial = dict(kwargs.get('initial') or {})
        if initial_system is not None:
            initial.setdefault('rating_system', initial_system.pk)
        if initial_version is not None:
            initial.setdefault('version', str(initial_version.pk))
        if initial.get('score') is not None:
            initial['score'] = services.format_number(initial['score'])
        kwargs['initial'] = initial
        super().__init__(*args, **kwargs)

        queryset = (
            RatingSystem.objects.filter(is_deleted=False)
            .select_related('owner')
            .order_by('name', 'pk')
        )
        system_field = self.fields['rating_system']
        system_field.queryset = queryset
        system_field.label_from_instance = (
            lambda obj: f'{obj.name} — {obj.owner.username} (max {obj.max_value})'
        )

        selected = None
        if self.is_bound:
            selected_id = self.data.get(self.add_prefix('rating_system'))
            if selected_id:
                try:
                    selected = queryset.filter(pk=selected_id).first()
                except (TypeError, ValueError):
                    selected = None
        else:
            selected = initial_system
            if selected is None:
                initial_id = initial.get('rating_system')
                if initial_id:
                    selected = queryset.filter(pk=initial_id).first()
        if selected is None:
            selected = queryset.first()
        self.selected_system = selected
        selected_version_id = None
        if self.is_bound:
            selected_version_id = (
                self.data.get(self.add_prefix('version')) or None
            )
        else:
            selected_version_id = initial.get('version') or None
        selected_version = None
        if selected is not None and selected_version_id:
            try:
                selected_version = selected.versions.filter(
                    pk=selected_version_id, is_deleted=False
                ).first()
            except (TypeError, ValueError):
                selected_version = None
        if selected_version is None and selected is not None:
            selected_version = selected.current_version
        self.selected_version = selected_version
        self.guide = services.rating_guide(selected, selected_version)

        choices = [('', 'Latest version')]
        if selected is not None:
            for version in selected.versions.filter(is_deleted=False).order_by(
                '-major', '-minor'
            ):
                choices.append((str(version.pk), f'Freeze to {version.label}'))
        self.fields['version'].choices = choices
        self.fields['version'].widget.attrs['aria-describedby'] = 'version-help'

    def system_versions_map(self):
        systems = self.fields['rating_system'].queryset.prefetch_related('versions')
        result = {}
        for system in systems:
            result[str(system.pk)] = [
                {'id': str(version.pk), 'label': version.label}
                for version in sorted(
                    (
                        version
                        for version in system.versions.all()
                        if not version.is_deleted
                    ),
                    key=lambda version: (version.major, version.minor),
                    reverse=True,
                )
            ]
        return result

    def clean(self):
        cleaned = super().clean()
        system = cleaned.get('rating_system')
        version_choice = cleaned.get('version')
        frozen = None
        if version_choice:
            if system is None:
                self.add_error('version', 'Choose a rating system first.')
            else:
                try:
                    frozen = RatingSystemVersion.objects.get(
                        pk=version_choice,
                        rating_system=system,
                        is_deleted=False,
                    )
                except (RatingSystemVersion.DoesNotExist, ValueError):
                    self.add_error(
                        'version',
                        'Choose a version that belongs to the selected rating system.',
                    )
        score = cleaned.get('score')
        if system is not None and score is not None:
            if score > Decimal(system.max_value):
                self.add_error(
                    'score',
                    f'Score cannot exceed the selected system maximum ({system.max_value}).',
                )
        cleaned['frozen_version'] = frozen
        return cleaned


class PrimaryCategoryForm(forms.Form):
    category = forms.ModelChoiceField(
        queryset=Category.objects.none(),
        required=False,
        empty_label='No primary category',
        label='Primary category',
    )

    def __init__(self, *args, subject, user, categories=None, **kwargs):
        self.subject = subject
        if categories is None:
            categories = Category.objects.filter(
                subject=subject, is_deleted=False
            )
        categories = categories.order_by('name', 'pk')
        initial = dict(kwargs.get('initial') or {})
        current = services.get_primary_category(user, subject)
        if current is not None and not categories.filter(pk=current.pk).exists():
            current = None
        initial.setdefault('category', current.pk if current else None)
        kwargs['initial'] = initial
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = categories
        self.fields['category'].help_text = (
            'Your overall score comes from this category when you have rated it. '
            'Otherwise the weighted category summary is used.'
        )
