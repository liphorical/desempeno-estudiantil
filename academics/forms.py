from django import forms


class CorreccionForm(forms.Form):
    nota = forms.DecimalField(max_digits=3, decimal_places=1, min_value=0, max_value=5)
    motivo = forms.CharField(max_length=500)
