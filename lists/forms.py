from django import forms

from .models import UserList


class UserListForm(forms.ModelForm):
    class Meta:
        model = UserList
        fields = ('name', 'description')
        labels = {
            'name': 'List name',
            'description': 'Description (optional)',
        }
        widgets = {
            'name': forms.TextInput(attrs={'maxlength': 150}),
            'description': forms.Textarea(attrs={'rows': 4}),
        }

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if not name:
            raise forms.ValidationError('List name is required.')
        return name
