"""Confirm access after a manual login on the MyTIM portal."""
from pathlib import Path

from homeassistant import config_entries
from homeassistant.helpers.update_coordinator import UpdateFailed

from . import DOMAIN, async_check


class MyTimConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        error = None
        if user_input is not None:
            try:
                result = await async_check(self.hass)
            except UpdateFailed:
                error = "probe_error"
            else:
                status = result.get("status")
                if status == "authenticated":
                    return self.async_create_entry(
                        title="MyTIM", data={"initial_check": result}
                    )
                error = status if status in {"login_required", "browser_open"} else "probe_error"
        path = Path(self.hass.config.path(".mytim-probe-url"))
        try:
            url = (await self.hass.async_add_executor_job(path.read_text)).strip()
        except OSError:
            return self.async_abort(reason="login_unavailable")
        return self.async_show_form(
            step_id="user", description_placeholders={"login_url": url},
            errors={"base": error} if error else {},
        )
