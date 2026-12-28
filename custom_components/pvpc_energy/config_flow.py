from homeassistant import config_entries
from homeassistant.helpers.selector import selector
from homeassistant.helpers.schema_config_entry_flow import SchemaFlowError
from typing import Any, Dict, Optional
import homeassistant.helpers.config_validation as cv
import voluptuous as vol
import logging
from .const import DOMAIN
from .ufd import UFD

_LOGGER = logging.getLogger(__name__)

AUTH_SCHEMA = {
    vol.Required('ufd_login'): cv.string,
    vol.Required('ufd_password'): cv.string,
    vol.Required('gmail_account'): cv.string,
    vol.Required('gmail_app_password'): cv.string
}
CUPS_SCHEMA = {
    vol.Required('cups'): cv.string,
    vol.Required('bills_number', default='5'): cv.positive_int
}

class PvpcEnergyConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    data: Optional[Dict[str, Any]]

    async def async_step_user(self, user_input: Optional[Dict[str, Any]] = None):
        if user_input is not None:
            log = {x: user_input[x] for x in user_input if x not in ['ufd_password', 'gmail_app_password']}
            _LOGGER.debug(f"pvpc_energy: async_step_user, user_input={log}")

            UFD.User = user_input['ufd_login']
            UFD.Password = user_input['ufd_password']
            UFD.GmailOtpAccount = user_input['gmail_account']
            UFD.GmailOtpAppPassword = user_input['gmail_app_password']
            self.data = user_input
            suuplyPoints = await UFD.supplyPoints()
            if len(suuplyPoints) == 0:
                return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(vol.Schema(AUTH_SCHEMA), user_input), errors={'base': 'cannot_connect'})
            self.data['cups_list'] = suuplyPoints
            return await self.async_step_cups()
        
        return self.async_show_form(step_id="user", data_schema=vol.Schema(AUTH_SCHEMA), errors=None)

    async def async_step_reconfigure(self, user_input: dict[str, Any] = None):
        return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(vol.Schema(AUTH_SCHEMA), self._get_reconfigure_entry().data), errors=None)
  
    async def async_step_cups(self, user_input: Optional[Dict[str, Any]] = None):
        CUPS_SCHEMA['cups'] = selector({
            "select": {
                "options": list(self.data['cups_list'].keys()),
            }
        })
        if user_input is not None:
            _LOGGER.debug(f"pvpc_energy: async_step_cups, user_input={user_input}")
            supply_point = self.data['cups_list'][user_input['cups']]
            self.data['cups'] = supply_point['cups']
            self.data['zip_code'] = supply_point['zip_code']
            self.data['power_high'] = supply_point['power_high']
            self.data['power_low'] = supply_point['power_low']
            self.data['contract_start_date'] = supply_point['contract_start_date']
            self.data['bills_number'] = user_input['bills_number']
            del self.data['cups_list']

            if self.source != config_entries.SOURCE_RECONFIGURE:
                return self.async_create_entry(title=self.data['cups'], data=self.data)
            else:
                return self.async_update_reload_and_abort(self._get_reconfigure_entry(), title=self.data['cups'], data_updates=self.data)

        else:
            _LOGGER.debug(f"cups: {list(self.data['cups_list'].keys())}")

        return self.async_show_form(step_id="cups", data_schema=vol.Schema(CUPS_SCHEMA), errors=None)