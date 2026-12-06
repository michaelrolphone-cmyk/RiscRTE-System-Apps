// Called immediately after IotWebConf has loaded its parameter buffers. The USB
// install pairs the private NVS partition with the same public app used for OTA.
Preferences factory;
if (factory.begin("rover-factory", true)) {
  const String ssid = factory.getString("ssid");
  const String password = factory.getString("password");
  const String admin = factory.getString("admin");
  factory.end();
  if (!ssid.isEmpty() && ssid.length() < IOTWEBCONF_WORD_LEN &&
      password.length() >= 8 && password.length() < IOTWEBCONF_PASSWORD_LEN &&
      admin.length() >= 12 && admin.length() < sizeof(param_auth_pass.value())) {
    const bool seeded = savedConfigLoaded &&
        strcmp(iotWebConf.getWifiSsidParameter()->valueBuffer, ssid.c_str()) == 0 &&
        strcmp(iotWebConf.getWifiPasswordParameter()->valueBuffer, password.c_str()) == 0 &&
        strcmp(iotWebConf.getApPasswordParameter()->valueBuffer, admin.c_str()) == 0 &&
        strcmp(param_auth_user.value(), "admin") == 0 &&
        strcmp(param_auth_pass.value(), admin.c_str()) == 0;
    if (!seeded) {
      strlcpy(iotWebConf.getWifiSsidParameter()->valueBuffer, ssid.c_str(), IOTWEBCONF_WORD_LEN);
      strlcpy(iotWebConf.getWifiPasswordParameter()->valueBuffer, password.c_str(), IOTWEBCONF_PASSWORD_LEN);
      strlcpy(iotWebConf.getApPasswordParameter()->valueBuffer, admin.c_str(), IOTWEBCONF_PASSWORD_LEN);
      strlcpy(param_auth_user.value(), "admin", sizeof(param_auth_user.value()));
      strlcpy(param_auth_pass.value(), admin.c_str(), sizeof(param_auth_pass.value()));
      strcpy(iotWebConf.getApTimeoutParameter()->valueBuffer, "0");
      iotWebConf.saveConfig();
      ESP.restart();
    }
  } else { while (true) delay(1000); }
} else { while (true) delay(1000); }
