from rest_framework.throttling import UserRateThrottle


class ExportUserRateThrottle(UserRateThrottle):
    scope = "exports"
