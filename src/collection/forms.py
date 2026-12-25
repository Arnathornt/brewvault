from typing import Any

from django import forms
from django.core.files.uploadedfile import UploadedFile

from collection.manabox import MAX_BYTES


class ImportForm(forms.Form):
    file = forms.FileField(
        label="ManaBox CSV file",
        widget=forms.FileInput(attrs={"accept": ".csv"}),
    )

    def clean_file(self) -> UploadedFile[Any]:
        file: UploadedFile[Any] = self.cleaned_data["file"]
        # Checked before reading it into memory.
        if file.size is None or file.size > MAX_BYTES:
            raise forms.ValidationError("The file is larger than 5 MB")
        return file
