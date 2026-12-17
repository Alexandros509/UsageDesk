"""Save user preferences before applying the corresponding runtime changes."""

from typing import Protocol

from ..rules.alerts import NotificationThresholdConfig
from ..rules.settings import AppPreferences


class Preferences(Protocol):
    def save(self, prefs: AppPreferences) -> None: ...


class AlertSettings(Protocol):
    def update_config(self, config: NotificationThresholdConfig) -> None: ...
    def reset_defaults(self) -> None: ...


class SettingsService:
    def __init__(self, store: Preferences, alerts: AlertSettings):
        self.store = store
        self.alerts = alerts

    def save(self, prefs: AppPreferences, alerts: NotificationThresholdConfig | None = None):
        clean = prefs.sanitized()
        self.store.save(clean)
        if alerts is not None:
            self.alerts.update_config(alerts)
        return clean

    def reset(self, previous: AppPreferences):
        defaults = self.save(AppPreferences(
            onboarding_completed=previous.onboarding_completed,
            acknowledged_version=previous.acknowledged_version,
        ))
        self.alerts.reset_defaults()
        return defaults
