from .translations import EN, KK


def lang(request):
    """
    Inject the translation dict `T` and the current language code `LANG`
    into every template context.
    Reads the language preference from UserProfile.language (default 'en').
    """
    lang_code = 'en'
    if request.user.is_authenticated:
        try:
            lang_code = request.user.profile.language
        except Exception:
            lang_code = 'en'

    T = KK if lang_code == 'kk' else EN
    return {'T': T, 'LANG': lang_code}
