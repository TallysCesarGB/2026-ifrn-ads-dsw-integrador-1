from django.db.models import Exists
from django.db.models import OuterRef
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework import permissions
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .feed import feed_queryset
from .models import Comment
from .models import Like
from .models import Post
from .models import Recommendation
from .permissions import IsCommentAuthorOrPostOwnerOrReadOnly
from .permissions import IsOwnerOrReadOnly
from .serializers import CommentSerializer
from .serializers import LikeActionSerializer
from .serializers import PostSerializer
from .serializers import RecommendActionSerializer


def _annotate(qs, user):
    qs = qs.with_counts()
    if user and user.is_authenticated:
        return qs.annotate(
            is_liked=Exists(Like.objects.filter(post=OuterRef("pk"), user=user)),
            is_recommended=Exists(
                Recommendation.objects.filter(
                    original_post=OuterRef("pk"),
                    recommended_by=user,
                ),
            ),
        )
    return qs


class PostListCreateView(generics.ListCreateAPIView):
    """GET /api/v1/posts/ — timeline pública · POST cria uma nova indicação."""

    serializer_class = PostSerializer
    # O site exige login para tudo; a API não lista posts a anônimos (#152).
    permission_classes = [permissions.IsAuthenticated]
    write_throttle_scope = "content"

    def get_queryset(self):
        qs = Post.objects.select_related("user", "user__profile").order_by(
            "-created_at",
        )
        return _annotate(qs, self.request.user)


class PostDetailView(generics.RetrieveDestroyAPIView):
    """GET /api/v1/posts/{id}/ · DELETE exclui a própria indicação (#47)."""

    serializer_class = PostSerializer
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrReadOnly]
    lookup_url_kwarg = "post_id"

    def get_queryset(self):
        qs = Post.objects.select_related("user", "user__profile")
        return _annotate(qs, self.request.user)


class FeedView(generics.ListAPIView):
    """GET /api/v1/feed/ — posts de quem o usuário autenticado segue e os
    que essas pessoas recomendaram (com fallback para timeline pública,
    igual ao comportamento do site)."""

    serializer_class = PostSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = feed_queryset(user).select_related("user", "user__profile")
        return _annotate(qs, user)


class PostLikeView(APIView):
    """POST /api/v1/posts/{id}/like/ — curte/descurte (toggle)."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "actions"

    serializer_class = LikeActionSerializer

    @extend_schema(request=None, responses=LikeActionSerializer)
    def post(self, request, post_id):
        post = get_object_or_404(Post, id=post_id)
        like, created = Like.objects.get_or_create(user=request.user, post=post)
        if not created:
            like.delete()
            liked = False
        else:
            liked = True
        return Response({"liked": liked, "likes_count": post.likes_count})


class PostRecommendView(APIView):
    """POST /api/v1/posts/{id}/recommend/ — recomenda/desfaz (toggle) a
    indicação de outra pessoa (#45). A própria indicação responde 400."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "actions"

    serializer_class = RecommendActionSerializer

    @extend_schema(request=None, responses=RecommendActionSerializer)
    def post(self, request, post_id):
        post = get_object_or_404(Post, id=post_id)
        if post.user_id == request.user.id:
            return Response(
                {"detail": "Não é possível recomendar a própria indicação."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        recommended = Recommendation.toggle(post, request.user)
        return Response(
            {
                "recommended": recommended,
                "recommendations_count": post.recommendations_count,
            },
        )


class PostCommentsView(generics.ListCreateAPIView):
    """GET/POST /api/v1/posts/{id}/comments/"""

    serializer_class = CommentSerializer
    permission_classes = [permissions.IsAuthenticated]
    write_throttle_scope = "content"

    def get_queryset(self):
        return Comment.objects.filter(post_id=self.kwargs["post_id"]).select_related(
            "user",
            "user__profile",
        )

    def perform_create(self, serializer):
        post = get_object_or_404(Post, id=self.kwargs["post_id"])
        serializer.save(post=post, user=self.request.user)


class CommentDetailView(generics.RetrieveDestroyAPIView):
    """GET/DELETE /api/v1/posts/{id}/comments/{comment_id}/ — exclui o
    comentário se for o autor dele ou o dono do post (#47)."""

    serializer_class = CommentSerializer
    permission_classes = [
        permissions.IsAuthenticated,
        IsCommentAuthorOrPostOwnerOrReadOnly,
    ]
    lookup_url_kwarg = "comment_id"

    def get_queryset(self):
        return Comment.objects.filter(post_id=self.kwargs["post_id"]).select_related(
            "post",
            "user",
            "user__profile",
        )
