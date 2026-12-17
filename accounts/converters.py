from django.urls import register_converter


class FollowListConverter:
    """As duas listas do perfil: quem segue a pessoa e quem ela segue."""

    regex = "seguidores|seguindo"

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value


register_converter(FollowListConverter, "follow_list")
