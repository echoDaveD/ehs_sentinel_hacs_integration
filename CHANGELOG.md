## [Unreleased]

### Changed

* Mark the daily and per-mode energy counters as `total_increasing` energy sensors for long-term statistics. Existing Home Assistant statistics may need repair after upgrading; manually increasing a counter will count as energy in that period.

## [2.2.6](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.2.5...v2.2.6) (2026-12-04)


### Bug Fixes

* handle invalid 'ffff' response in NASA_OUTDOOR_COMP1_ORDER_HZ processing ([#93](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/93)) fixes [#91](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/91) ([ed67bcc](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/ed67bcc9be745641fee965f1dabd3056668bfa56))

## [2.2.5](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.2.4...v2.2.5) (2026-12-01)


### Bug Fixes

* add ModbusInterfaceModuleHomely to AddressClassEnum fix  [#88](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/88) ([0a8e45a](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/0a8e45a3d6b43b85935640e3ac693032069d4414))

## [2.2.4](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.2.3...v2.2.4) (2026-11-30)


### Bug Fixes

* prevent uninitialized zero target flow temp on startup ([#89](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/89)) ([296e9b1](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/296e9b1302df6b352573dc3ec9cfd2cd6233103f))

Use None instead of 0 as fallback when reading target flow temperature keys in
_handle_sollvl. Missing values are no longer published as 0 on restart while
valid 0 values (such as in cooling mode) remain allowed when not None.

## [2.2.3](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.2.2...v2.2.3) (2026-11-28)


### Bug Fixes

*  Switch platform type for NASA_OUTDOOR_MAINEEV1-5 from number/slider to sensor ([dca92da](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/dca92dabb678701803e0b91a0a6eecfd0d068205))

fix:  Add state_class: measurement and unit_of_measurement: steps so Home Assistant records them as continuous numerical time series

## [2.2.2](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.2.1...v2.2.2) (2026-11-15)


### Bug Fixes

* **sensor:** legecy value restore path added ([f3f2867](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/f3f2867bed1aa20efeff1501bde64a2d9991a4a2))

fix: add service to set counter values and update translations for Users who already has migrated and values are gone
fix: remove default entity registry enabled attribute from multiple components
fix(sensor): ensure string values are preserved for STR type sensors

## [2.2.1](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.2.0...v2.2.1) (2026-11-14)


### Bug Fixes
fix(number): handle None min/max values to prevent TypeError
- Add default min/max/step values in NumberEntity properties to handle cases where configuration is missing
- Default values: min=0, max=100, step=1
- Add missing min/max configuration to VAR_OUT_WATER_PRESSURE in NASA repository
  - Set min=0, max=10 bar for water pressure sensor
- Fixes TypeError when Home Assistant tries to calculate step from None values

Closes issue where VAR_OUT_WATER_PRESSURE caused 'unsupported operand type(s) for -: NoneType and NoneType'

# [2.2.0](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.1.2...v2.2.0) (2026-11-12)


### Features

* feat: Add service to log software versions and enhance structure decoding

- Introduced a new service `log_software_versions` to log current outdoor MICOM, indoor MICOM, and EEPROM versions.
- Updated the `MessageProcessor` to log software versions once all required values are received.
- Implemented a `structure_decoder` to decode payloads based on defined schemas, improving data handling.
- Enhanced the `nasa_repository.yml` with new decoding schemas for various messages.
- Refactored `MessageProducer` to handle read requests more efficiently by grouping messages based on routing metadata.
- Added comprehensive tests for the new structure decoder and its integration with existing functionality.

* refactor: Update EHSSentinelSensor to use RestoreSensor and enhance state restoration logic fixes https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/76

* feat: Enhance COP calculation and add mode energy totals initialization fixes https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/76

* feature: Add unit tests for sensor restoration and NASA packet validation

- Implement tests for temperature and energy restoration in `test_sensor.py` to ensure correct handling of display unit conversions and live value updates.
- Introduce `test_structure_decoder.py` to validate numeric decoding with signed repository metadata.
- Create `test_coordinator.py` for comprehensive testing of the coordinator's functionality, including confirmation handling and polling behavior.
- Add `test_nasa_packet.py` to validate NASA packet parsing and error handling.
- Establish `test_sensor_ha_restore.py` to verify sensor state restoration in a real Home Assistant environment.

* fix: Enhance mode energy totals handling and improve logging for COP calculations  fixes https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/76

* feat: Add VAR_OUT_WATER_PRESSURE with sensor configuration and properties fixes https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/77

* feat: Add reverse arithmetic for NASA_SET_TEMP and make it writable fixes https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/54

## [2.1.2](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.1.1...v2.1.2) (2026-10-18)


### Bug Fixes

* add handling for invalid raw values in message processing (for example: ffff for error_code1_outdoor) ([#75](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/75)) ([c21b817](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/c21b817cc500a3b6ad629d207fd45e584821175a))

## [2.1.1](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.1.0...v2.1.1) (2026-10-18)


### Bug Fixes

* enhance error logging for message processing (fixes [#69](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/69)) ([#74](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/74)) ([1cff9cb](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/1cff9cb3f1130b51414952d3540b1eaf1f5db87f))
* add indoor/outdoor class discrimination on  error code 1 (fixes [#73](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/73)) ([#74](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/74)) ([1cff9cb](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/1cff9cb3f1130b51414952d3540b1eaf1f5db87f))

# [2.1.0](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.0.2...v2.1.0) (2026-10-17)


### Features

* disable unused entities by default and only process known entities closes [#65](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/65) ([b813d12](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/b813d12e5ead358d0edcf6fc04242168cb42955b)), closes [#67](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/67)
Entities are now disabled by default and only enabled once they receive
a value, which keeps the entity registry clean on first setup.
The MessageProcessor now checks whether a message belongs to a known
entity before processing it, and only confirms writes/reads otherwise.

* feat(entities): disable unused entities by default until they receive a value closes #65
* feat(polling): add polling YAML message handling and improve entity request logic
* feat(polling): add error handling and defaults to polling YAML parsing
* fix(select): add missing option for ENUM_IN_FSV_4051 value 3 = 70% fixes #67
* fix(coordinator): remove unused entity disabling logic
* fix(translations): update translations for known entity handling
  
## [2.0.2](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.0.1...v2.0.2) (2026-10-04)


### Bug Fixes

* correct variable assignment in DHW power store update fixes [#63](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/63) ([#64](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/64)) ([ce8bfa8](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/ce8bfa85081fb2846171e963a61a3604048ba0dc))

## [2.0.1](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v2.0.0...v2.0.1) (2026-09-25)


### Bug Fixes

* update platform selection logic to consider writable mode fixes [#61](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/61) ([#62](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/62)) ([f8a620d](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/f8a620d7d547d27ba6a5d9d530dae552ec8de3d6))

# [2.0.0](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v1.1.11...v2.0.0) (2026-08-27)


* feat!: add multi-device support with config migration ([#60](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/60)) ([d6f1b86](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/d6f1b86265080e4f22603de0dff36a2662d71e5a))


### Bug Fixes

* add missing idle enum values for SERVICEOPERATION, OD_EEV_VALVE, INDOOR_DEFROST_STEP ([#59](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/59)) ([6b37268](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/6b37268f7073560ffa8799b3a12ddf935186f85e))


### BREAKING CHANGES

* The integration now supports multiple EHS Sentinel
devices simultaneously. Existing single-device configurations are
automatically migrated to the new config schema on first load.
Device-specific service calls now require a device_id parameter.

* implement multi-device coordinator architecture with device_id-based
  resolution and service call routing
* pre-initialize coordinator data from nasa_repository at startup so
  all entities are registered immediately instead of being created
  dynamically on first data receipt
* add seen_once tracking to suppress unavailable state on first poll
  before the device has responded
* migrate config entries from legacy single-device schema to
  multi-device layout
* enhance TCP task lifecycle management and connection logging per
  device instance
* enhance legacy naming scheme fallback and config entry title-based
  log file naming
* add defrost operation options in NASA repository
* extend operation mode handling to include COOL in MessageProcessor
* update README with multi-device setup instructions and Waveshare
  wiring example

## [1.1.11](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v1.1.10...v1.1.11) (2026-07-28)


### Bug Fixes

* refactor value retrieval logic in MessageProcessor for improved clarity ([#57](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/57)) ([30552d0](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/30552d0964d1968568b1d3c5efacb1a72a39b036))

## [1.1.10](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v1.1.9...v1.1.10) (2026-07-04)


### Bug Fixes

* add missing value definition for outdoor defrost operation steps ([#53](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/53)) ([15e7293](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/15e72935b624a4d3043701719c8944a5de4a1475))

## [1.1.9](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v1.1.8...v1.1.9) (2026-06-28)


### Bug Fixes

* update temperature limits for NASA samsung_ehssentinel_indoorsettempwaterout and samsung_ehssentinel_intempwateroutlettargetzone2f ([#52](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/52)) ([f90e66f](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/f90e66fd5ceff395b0e99b023189389911aa6b46))

## [1.1.8](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v1.1.7...v1.1.8) (2026-06-12)


### Bug Fixes

* enhance TCP connection handling with keepalive and timeout management  fixes [#51](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/51) ([cf4d116](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/cf4d1165268f82e3071d107bf8fa74526b174ad6))

## [1.1.7](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v1.1.6...v1.1.7) (2026-05-12)


### Bug Fixes

* add option 2 (75°C) for ENUM_OUT_EHS_WATEROUT_TYPE for r290 heat pumps ([5b795d0](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/5b795d03f11e6f62c8c3a695cc017c7dd8234d51))

## [1.1.6](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v1.1.5...v1.1.6) (2026-04-12)


### Bug Fixes

* update DHW mode handling to use VALVE instead of POWER ([941f6dc](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/941f6dc61d3eb857cc89f8da2f41c0d3ecc12c8e))
* add new entities for Remote Controller Room Temp. Control (FSV 2093) and Booster Heater (FSV 3031/3033) in dashboard templates) ([941f6dc](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/941f6dc61d3eb857cc89f8da2f41c0d3ecc12c8e))

## [1.1.5](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v1.1.4...v1.1.5) (2026-03-12)


### Bug Fixes

* refactor symbol fix missing references ([728ad4a](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/728ad4af77754d936ea1721e3ffedea3a17ce138))

## [1.1.4](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v1.1.3...v1.1.4) (2026-03-12)


### Bug Fixes

* change read request confirmation logging in message_producer ([37c1145](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/37c114591f02b94105f69158fe9a5a40453d8329)), closes [#43](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/43)
* rename commitlint.config file from js to cjs ([e8c0b57](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/e8c0b57cf6fa2541093c2c510f4a0bcdc8177da6))

## [1.1.3](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/compare/v1.1.2...v1.1.3) (2026-03-12)


### Bug Fixes

* conventional commit implementieren ([6069c5c](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/6069c5c3aad0b6d21b943fb42f5bcce1f5a2a6b8))
* fix naming in dashboards ( renames Power to Energy for Kwh entities) fix [#40](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/issues/40) ([58a29d1](https://github.com/echoDaveD/ehs_sentinel_hacs_integration/commit/58a29d1e2be1b5103f269c4026adab47160b21fa))
