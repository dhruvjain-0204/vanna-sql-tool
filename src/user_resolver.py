"""User resolver for extracting user identity from requests."""

from vanna.core.user import UserResolver, User, RequestContext


class SimpleUserResolver(UserResolver):
    """Simple user resolver for basic authentication."""
    
    async def resolve_user(self, request_context: RequestContext) -> User:
        """
        Resolve user from request context.
        
        Args:
            request_context: Request context
            
        Returns:
            User object
        """
        # Extract user email from cookie (or default)
        user_email = request_context.get_cookie('vanna_email') or 'guest@example.com'
        
        # Determine group based on email
        group = 'admin' if user_email == 'admin@example.com' else 'users'
        
        return User(
            id=user_email,
            email=user_email,
            group_memberships=[group]
        )
