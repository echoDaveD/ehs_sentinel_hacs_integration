import logging
import asyncio
import re
import socket
import yaml
import gzip
import queue
import shutil
import time
from datetime import datetime
import traceback

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers import entity_registry as er

from .message_processor import MessageProcessor
from .message_producer import MessageProducer
from .structure_decoder import decode_structure
from .nasa_packet import NASAPacket, AddressClassEnum 
from .const import DOMAIN, DEVICE_ID, PLATFORM_SENSOR, PLATFORM_NUMBER, PLATFORM_SWITCH, PLATFORM_BINARY_SENSOR, PLATFORM_SELECT, LEGACY_INSTANCE_NAME, CONF_NAMING_SCHEME, NAMING_SCHEME_LEGACY
from logging.handlers import QueueHandler, QueueListener, TimedRotatingFileHandler
from pathlib import Path

VALID_PLATFORMS = {
    PLATFORM_SENSOR,
    PLATFORM_NUMBER,
    PLATFORM_SWITCH,
    PLATFORM_BINARY_SENSOR,
    PLATFORM_SELECT,
}
PLATFORM_LOG_ORDER = (
    PLATFORM_SENSOR,
    PLATFORM_NUMBER,
    PLATFORM_SWITCH,
    PLATFORM_BINARY_SENSOR,
    PLATFORM_SELECT,
)

_LOGGER = logging.getLogger(__name__)


class _InstanceLoggerAdapter(logging.LoggerAdapter):
    """Prepends the coordinator instance name to every log message."""

    def process(self, msg, kwargs):
        return f"[{self.extra['instance']}] {msg}", kwargs


EHS_PACKET_WORKERS = 1
EHS_PACKET_SLOW_DEBUG_SECONDS = 1.0
EHS_PACKET_QUEUE_MAXSIZE = 100  # Maximale Queue-Größe
EHS_PACKET_QUEUE_WARN_THRESHOLD = 0.8  # 80% Warnschwelle
EHS_PACKET_QUEUE_WARN_INTERVAL = 10

class EHSSentinelCoordinator(DataUpdateCoordinator):
    """Coordinator für EHS Sentinel, verwaltet Daten und Entitäten."""

    def __init__(self, hass, config_entry, config_dict, nasa_repo):
        super().__init__(hass, _LOGGER, name="EHS Sentinel Coordinator")

        self.config_entry = config_entry

        self.ip = config_dict['ip']
        self.port = config_dict['port']
        self.instance_name = config_dict.get('name') or LEGACY_INSTANCE_NAME
        self._logger = _InstanceLoggerAdapter(_LOGGER, {"instance": self.instance_name})
        self.writemode = config_dict['write_mode']
        self.polling = config_dict['polling']
        self.extended_logging = config_dict['extended_logging']
        self.polling_yaml = self._parse_polling_yaml(config_dict['polling_yaml'])
        self.diagnostic_logs = config_dict['diagnostic_logs']
        self.indoor_address = None
        self.outdoor_address = None
        self.force_refresh = config_dict['force_refresh']
        self.only_known_entities = config_dict["only_known_entities"]
        self.nasa_repo = nasa_repo
        self._warned_unknown_entities = set()
        self.processor = MessageProcessor(hass, self)
        self.producer = MessageProducer(hass, self)
        self.running = True
        self.data = {}
        self._packet_logger = None
        self._packet_log_listener = None
        self._packet_log_queue_handler = None
        self._packet_log_file_handler = None
        self._data_lock = asyncio.Lock()
        self._entity_adders = {}
        self._entity_factories = {}
        self._write_confirmations = {}
        self._read_confirmations = {}
        self._diagnostic_task = None
        self._tcp_task = None
        self._tcp_read_task = None
        self._tcp_write_task = None
        self._tcp_reader = None
        self._tcp_writer = None
        self._tcp_polling_tasks = {}
        self._packet_queue = asyncio.Queue(maxsize=EHS_PACKET_QUEUE_MAXSIZE)
        self._packet_workers = []
        self._last_packet_queue_warning = None
        self._dropped_packets = 0
        self.stats = {
            "packets_read": 0,
            "packets_processed": 0,
            "packets_processed_not_indoor_outdoor": 0,
            "packets_requested": 0,
        }
        
        preinitialized_counts = {platform: 0 for platform in PLATFORM_LOG_ORDER}
        self._naming_scheme = self._resolve_naming_scheme(hass)
        self._stats_lock = asyncio.Lock()
        self._logger.info("EHS Sentinel Coordinator Instance starting with configuration:")
        self._logger.info(f"         Instance Name: {self.config_entry.title}")
        self._logger.info(f"         Naming Scheme: {self._naming_scheme}")
        self._logger.info(f"         Version: {self.config_entry.version}")
        self._logger.info(f"         IP: {self.ip}")
        self._logger.info(f"         Port: {self.port}")
        self._logger.info(f"         Write Mode: {self.writemode}")
        self._logger.info(f"         Polling: {self.polling}")
        self._logger.info(f"         extended_logging: {self.extended_logging}")
        self._logger.info(f"         Force Refresh: {self.force_refresh}")
        self._logger.info(f"         Only Known Entities: {self.only_known_entities}")
        # Vorinitialisiere coordinator.data mit allen entity-faehigen Eintraegen aus nasa_repo,
        # damit Plattform-Setups beim Start alle moeglichen Entities anlegen koennen.
        for key, meta in (nasa_repo.items() if nasa_repo else []):
            if not isinstance(meta, dict):
                continue

            hass_opts = meta.get("hass_opts")
            if not isinstance(hass_opts, dict):
                continue
            if self.only_known_entities and not hass_opts.get("known", False):
                continue

            default_platform = hass_opts.get("default_platform")
            writable_platform = hass_opts.get("platform", {}).get("type")

            # Bevorzuge bei Writable-Items die steuerbare Plattform, sonst fallback auf default_platform.
            platform = writable_platform if (hass_opts.get("writable") and self.writemode) else default_platform
            if platform not in VALID_PLATFORMS:
                platform = default_platform
            if platform not in VALID_PLATFORMS:
                continue

            self.data.setdefault(platform, {})
            if platform == PLATFORM_NUMBER:
                val = 0
            else:
                val = None

            self.data[platform].setdefault(self.processor._normalize_name(key), {
                "value": val,
                "nasa_name": meta.get("nasa_name", key),
                "nasa_last_seen": meta.get("nasa_last_seen", None),
                "seen_once": False,
            })
            preinitialized_counts[platform] += 1

        if self.extended_logging:
            summary = ", ".join(
                f"{platform}={preinitialized_counts[platform]}"
                for platform in PLATFORM_LOG_ORDER
                if preinitialized_counts[platform] > 0
            )
            self._logger.info("Pre-initialized entities: %s", summary or "none")

    def _parse_polling_yaml(self, raw_yaml) -> dict:
        """Parse the polling configuration, tolerating empty or invalid YAML."""
        try:
            parsed = yaml.safe_load(raw_yaml) if raw_yaml else None
        except yaml.YAMLError as e:
            self._logger.error("Invalid polling configuration YAML, polling disabled: %s", e)
            return {}

        if parsed is None:
            return {}

        if not isinstance(parsed, dict):
            self._logger.error(
                "Polling configuration must be a mapping, got %s; polling disabled",
                type(parsed).__name__,
            )
            return {}

        return parsed

    def _polling_yaml_messages(self) -> set:
        """All NASA messages listed in the polling configuration groups."""
        messages = set()
        for group in (self.polling_yaml.get('groups') or {}).values():
            if isinstance(group, list):
                messages.update(group)
        return messages

    def should_process_nasa_name(self, nasa_name):
        if not self.only_known_entities:
            return True

        hass_opts = self.nasa_repo.get(nasa_name, {}).get("hass_opts", {})
        if hass_opts.get("known", False):
            return True

        if nasa_name not in self._warned_unknown_entities:
            self._warned_unknown_entities.add(nasa_name)
            self._logger.warning(
                "Ignoring NASA message marked as unknown in repository: %s",
                nasa_name,
            )
        return False

    async def _inc_stat(self, key: str, value: int = 1):
        async with self._stats_lock:
            self.stats[key] += value

    def create_write_confirmation(self, msgname, value):
        event = asyncio.Event()
        self._write_confirmations[msgname] = {"event": event, "value": value}
        return event
    
    def confirm_write(self, msgname, value):
        event = self._write_confirmations.get(msgname, {}).get("event", None)
        event_value = self._write_confirmations.get(msgname, {}).get("value", None)
        
        if event is not None and event_value is not None:
            if event_value == value:
                self._logger.info(f"Confirming write for {msgname} with value: {value}, target value was: {event_value}")
                event.set()
                del self._write_confirmations[msgname]
    
    def create_read_confirmation(self, msgname):
        event = asyncio.Event()
        self._read_confirmations[msgname] = event
        return event
    
    def confirm_read(self, msgname):
        event = self._read_confirmations.get(msgname, None)
        if event:
            event.set()
            del self._read_confirmations[msgname]

    def uses_legacy_naming(self) -> bool:
        config_entry = getattr(self, "config_entry", None)
        if not config_entry:
            return True
        return self._naming_scheme == NAMING_SCHEME_LEGACY

    def _resolve_naming_scheme(self, hass) -> str:
        """Keep legacy naming for an entry if it already owns legacy entities."""
        config_entry = getattr(self, "config_entry", None)
        if not config_entry:
            return NAMING_SCHEME_LEGACY

        configured_scheme = config_entry.data.get(CONF_NAMING_SCHEME, NAMING_SCHEME_LEGACY)
        if configured_scheme == NAMING_SCHEME_LEGACY:
            return NAMING_SCHEME_LEGACY

        entity_reg = er.async_get(hass)
        existing_entities = er.async_entries_for_config_entry(entity_reg, config_entry.entry_id)
        if any(
            entity_entry.platform == DOMAIN and entity_entry.unique_id and entity_entry.unique_id.startswith(DEVICE_ID)
            for entity_entry in existing_entities
        ):
            self._logger.info(
                "Detected legacy entities for entry %s; keeping legacy naming for all entities",
                config_entry.entry_id,
            )
            return NAMING_SCHEME_LEGACY

        return configured_scheme

    def device_info(self) -> DeviceInfo:
        if self.uses_legacy_naming():
            return DeviceInfo(
                identifiers = {("samsung_ehssentinel",)},
                name = self.instance_name,
                manufacturer = "echoDave",
                model = "EHS Sentinel",
                sw_version = "2.2.6",
            )

        config_entry = getattr(self, "config_entry", None)
        entry_id = config_entry.entry_id if config_entry else None
        device_identifier = entry_id or f"{self.ip}:{self.port}"

        return DeviceInfo(
            identifiers = {(DOMAIN, device_identifier)},
            name = self.instance_name,
            manufacturer = "echoDave",
            model = "EHS Sentinel",
            sw_version = "2.2.6",
        )
    
    def register_entity_adder(self, category, adder, entity_factory):
        self._entity_adders[category] = adder
        self._entity_factories[category] = entity_factory
        self._logger.debug(f"Entity adder registered: {self._entity_adders}")

    def _enable_entity_after_first_value(self, category, key, entity_data, entity):
        entity_id = getattr(entity, "entity_id", None)
        if not entity_id:
            return

        entity_registry = er.async_get(self.hass)
        registry_entry = entity_registry.async_get(entity_id)
        if (
            registry_entry is None
            or registry_entry.disabled_by != er.RegistryEntryDisabler.INTEGRATION
        ):
            return

        entity_registry.async_update_entity(entity_id, disabled_by=None)
        if not entity_data.get("_entity_add_pending", False):
            entity_adder = self._entity_adders.get(category)
            entity_factory = self._entity_factories.get(category)
            if entity_adder is not None and entity_factory is not None:
                entity = entity_factory(
                    self, key, nasa_name=entity_data.get("nasa_name")
                )
                entity_data["_entity"] = entity
                entity_data["_entity_add_pending"] = True
                entity_adder([entity])
        self._logger.info("Enabled entity after receiving a value: %s", entity_id)

    async def update_data_safe(self, parsed):
        async with self._data_lock:
            for category, values in parsed.items():
                if category not in self.data:
                    self.data[category] = {}
                for key, val_dict in values.items():
                    current_data = self.data[category].get(key, {})
                    seen_once = current_data.get("seen_once", False) or val_dict.get("seen_once", True)
                    enriched_val_dict = {**val_dict, "seen_once": seen_once}
                    entity = current_data.get('_entity')
                    if entity is None:
                        if current_data:
                            # Entity wird statisch im Plattform-Setup erzeugt; hier nur Daten mergen.
                            self.data[category][key].update(enriched_val_dict)
                        else:
                            self._logger.debug(
                                "Ignoring runtime key not present in statically preloaded repository: %s/%s",
                                category,
                                key,
                            )
                    else:
                        first_value = seen_once and not current_data.get("seen_once", False)
                        # Wert direkt im Entity-Objekt aktualisieren
                        if hasattr(entity, 'update_value'):
                            entity.update_value(enriched_val_dict)
                        self.data[category][key].update(enriched_val_dict)
                        if first_value:
                            self._enable_entity_after_first_value(
                                category, key, current_data, entity
                            )

    async def _async_update_data(self):
        """Fetch data from source."""
        # Hier kannst du z.B. aktuelle Daten zurückgeben oder einfach ein leeres Dict
        return self.data

    async def start_ehs_sentinel(self):
        self._logger.info("Starting EHS Sentinel Coordinator..")
        self._packet_logger = await self.setup_packet_logger()
        self._tcp_task = asyncio.create_task(self._tcp_loop())
        if self.diagnostic_logs:
            try:
                if self._diagnostic_task is None:
                    self._diagnostic_task = asyncio.create_task(self._start_log_task())
            except Exception:
                self._logger.exception("Failed to start diagnostic task")
        # Starte Packet-Worker
        for _ in range(EHS_PACKET_WORKERS):
            self._packet_workers.append(asyncio.create_task(self._packet_worker()))

    async def _cancel_task(self, task: asyncio.Task | None, task_name: str, timeout: float = 5.0):
        """Cancel and await a task with timeout so shutdown cannot hang indefinitely."""
        if task is None:
            return

        if task.done():
            return

        task.cancel()
        try:
            await asyncio.wait_for(task, timeout=timeout)
        except asyncio.CancelledError:
            self._logger.info("%s cancelled", task_name)
        except asyncio.TimeoutError:
            self._logger.warning("%s did not stop within %.1f seconds", task_name, timeout)
        except Exception:
            self._logger.exception("Unexpected error while cancelling %s", task_name)

    async def _close_tcp_writer(self):
        """Close the current TCP writer to immediately unblock pending reads."""
        writer = self._tcp_writer
        if writer is None:
            return

        self._tcp_writer = None
        try:
            writer.close()
            await asyncio.wait_for(writer.wait_closed(), timeout=5)
        except asyncio.TimeoutError:
            self._logger.warning("TCP writer did not close within 5 seconds")
        except Exception:
            # Writer may already be closed or unusable during shutdown.
            pass

        if self.producer is not None:
            self.producer.set_writer(None)

    async def _abort_tcp_reader(self):
        """Abort reader transport to force pending reader.read() futures to wake up."""
        reader = self._tcp_reader
        if reader is None:
            return

        self._tcp_reader = None
        try:
            transport = getattr(reader, "_transport", None)
            if transport is not None:
                transport.abort()
        except Exception:
            pass

    async def stop(self):
        self._logger.info("Stopping EHS Sentinel Coordinator...")
        self.running = False

        await self._close_tcp_writer()
        await self._abort_tcp_reader()

        await self._cancel_task(self._tcp_read_task, "TCP read task")
        self._tcp_read_task = None

        await self._cancel_task(self._tcp_write_task, "TCP write task")
        self._tcp_write_task = None

        for poller_name, task in list(self._tcp_polling_tasks.items()):
            await self._cancel_task(task, f"Polling task '{poller_name}'")
        self._tcp_polling_tasks.clear()

        await self._cancel_task(self._tcp_task, "TCP loop task")
        self._tcp_task = None
        
        if self._diagnostic_task:
            self._diagnostic_task.cancel()
            try:
                await self._diagnostic_task
            except asyncio.CancelledError:
                self._logger.info("Diagnostic task cancelled")

        # Stoppe Packet-Worker
        for worker in self._packet_workers:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                self._logger.info("Packet worker cancelled")
        self._packet_workers.clear()

        if self._packet_log_listener is not None:
            await self.hass.async_add_executor_job(self._stop_packet_logger_sync)

        self.producer = None
        self.processor = None

        self._logger.info("EHS Sentinel Coordinator stopped")

    async def setup_packet_logger(self):
        return await self.hass.async_add_executor_job(self._setup_packet_logger_sync)
    
    def _log_packet(self, message: str):
        if self._packet_logger:
            self._packet_logger.info(message)
    
    def _setup_packet_logger_sync(self):
        log_dir = Path(
            self.hass.config.path("www", DOMAIN, "logs")
        )
        log_dir.mkdir(parents=True, exist_ok=True)

        logger = logging.getLogger(
            f"{DOMAIN}.packet_logger.{self.config_entry.entry_id}"
        )
        logger.setLevel(logging.INFO)
        logger.propagate = False # Verhindert doppelte Logs

        handler = TimedRotatingFileHandler(
            log_dir / f"packet_{self.config_entry.title}.log",
            when="midnight",
            interval=1,
            backupCount=3,
            encoding="utf-8",
        )

        handler.setFormatter(
            logging.Formatter(
                "[%(asctime)s.%(msecs)03d] %(message)s",
                datefmt="%Y-%m-%d, %H:%M:%S",
            )
        )

        
        def namer(name):
            return name + ".gz"

        def rotator(source, dest):
            with open(source, "rb") as f_in:
                with gzip.open(dest, "wb") as f_out:
                    shutil.copyfileobj(f_in, f_out)
            Path(source).unlink()  # Original löschen

        handler.namer = namer
        handler.rotator = rotator

        log_queue = queue.Queue()
        queue_handler = QueueHandler(log_queue)
        listener = QueueListener(log_queue, handler, respect_handler_level=True)
        logger.addHandler(queue_handler)
        listener.start()
        self._packet_log_queue_handler = queue_handler
        self._packet_log_file_handler = handler
        self._packet_log_listener = listener
        return logger

    def _stop_packet_logger_sync(self):
        if self._packet_log_listener is not None:
            self._packet_log_listener.stop()
            self._packet_log_listener = None

        if self._packet_logger is not None and self._packet_log_queue_handler is not None:
            self._packet_logger.removeHandler(self._packet_log_queue_handler)
        if self._packet_log_queue_handler is not None:
            self._packet_log_queue_handler.close()
            self._packet_log_queue_handler = None
        if self._packet_log_file_handler is not None:
            self._packet_log_file_handler.close()
            self._packet_log_file_handler = None
        self._packet_logger = None

    async def _tcp_loop(self):
        writer = None
        while self.running:
            read_task = None
            write_task = None
            try:
                self._logger.info("Attempting to connect to TCP device...")
                reader, writer = await asyncio.open_connection(self.ip, self.port)
                self._tcp_reader = reader
                self._tcp_writer = writer

                # Enable TCP keepalive so the OS detects dead peers even when we
                # never transmit (write_mode=false, polling=false).
                sock = writer.get_extra_info("socket")
                if sock is not None:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                    try:
                        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 30)
                        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 10)
                        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
                    except AttributeError:
                        pass  # TCP_KEEPIDLE/INTVL/CNT not available on this platform

                self.producer.set_writer(writer)
                read_task = asyncio.create_task(self._tcp_read(reader))
                write_task = asyncio.create_task(self._tcp_write())
                self._tcp_read_task = read_task
                self._tcp_write_task = write_task

                # Avoid awaiting _tcp_read_task directly. A direct await can keep
                # _tcp_loop in cancelling state during HA shutdown when the reader
                # does not unwind quickly enough.
                while self.running and not read_task.done():
                    await asyncio.sleep(0.5)

                if not read_task.done():
                    await self._cancel_task(read_task, "TCP read task")

                if read_task.done() and not read_task.cancelled():
                    read_exc = read_task.exception()
                    if read_exc is not None:
                        raise read_exc

                if write_task is not None and not write_task.done():
                    write_task.cancel()
                    try:
                        await write_task
                    except asyncio.CancelledError:
                        pass
            except (ConnectionRefusedError, ConnectionResetError, OSError) as e:
                self._logger.error(f"TCP connection failed or lost: {e}")
                await asyncio.sleep(5)  # wait before reconnect
            except asyncio.CancelledError:
                self._logger.info("TCP loop cancelled")
                await self._abort_tcp_reader()
                await self._cancel_task(read_task, "TCP read task")
                self._tcp_read_task = None
                await self._cancel_task(write_task, "TCP write task")
                self._tcp_write_task = None
                break
            except Exception as e:
                self._logger.error(f"Unexpected error in TCP loop: {e}")
                self._logger.error(traceback.format_exc())
                await asyncio.sleep(5)
            finally:
                # Always close the writer so we don't leak sockets or leave
                # zombie clients on the bridge side.
                if writer is not None:
                    try:
                        writer.close()
                        await asyncio.wait_for(writer.wait_closed(), timeout=5)
                    except Exception:
                        pass
                    writer = None
                    if self._tcp_writer is not None:
                        self._tcp_writer = None

                await self._cancel_task(read_task, "TCP read task")
                await self._cancel_task(write_task, "TCP write task")
                if self._tcp_read_task is read_task:
                    self._tcp_read_task = None
                if self._tcp_write_task is write_task:
                    self._tcp_write_task = None

                if self._tcp_reader is not None:
                    self._tcp_reader = None

                if self.processor is not None:
                    await self.processor.async_reset_cop()

                if self.producer is not None:
                    self.producer.set_writer(None)

        self._logger.info("TCP loop finished")

    async def _tcp_write(self):
        self._logger.info("Starting TCP write task")
        try:
            await asyncio.sleep(10)  # Initial delay before sending first request

            if self.indoor_address is None or self.outdoor_address is None:
                self._logger.info("Waiting for auto-detection of Indoor/Outdoor Unit Addresses...")
                counter = 0
                while (self.indoor_address is None or self.outdoor_address is None) and self.running:
                    await asyncio.sleep(5)
                    counter += 1
                    if counter >= 60:
                        self._logger.warning("Auto-detection of Indoor/Outdoor Unit Addresses timed out after 60 seconds.")
                        break

            if self.writemode:
                await self.request_all_writable_entities() # Request all writable entities
                await asyncio.sleep(300) # wait longer, all fsv are polled here, so we have most data available
            else:
                await asyncio.sleep(20) # Wait for initial data to be processed

            if self.polling:
                for poller in self.polling_yaml.get('fetch_interval') or []:
                    if poller.get('enable'):
                        poller_name = poller['name']
                        # Starte pro Poller nur einen Task, falls nicht schon laufend
                        if poller_name not in self._tcp_polling_tasks or self._tcp_polling_tasks[poller_name].done():
                            await asyncio.sleep(1)
                            task = asyncio.create_task(self.make_default_request_packet(poller=poller))
                            self._tcp_polling_tasks[poller_name] = task
        except asyncio.CancelledError:
            self._logger.info("TCP write task cancelled")
        except Exception as e:
            self._logger.error("Unexpected error in TCP write task")
            self._logger.error(f"{e}")
            self._logger.error(traceback.format_exc())

    async def request_all_writable_entities(self):
        self._logger.info("Requesting all writable entities")

        # Ohne Polling duerfen die in der Polling-YAML gefuehrten Messages (FSV) nie angefragt werden.
        excluded = set() if self.polling else self._polling_yaml_messages()

        entities = []
        skipped = 0
        for entity in self.nasa_repo:
            if self.nasa_repo[entity]['hass_opts']['writable'] and self.writemode:
                if entity in excluded:
                    skipped += 1
                    continue
                self._logger.debug(f"Requesting writable entity: {entity}")
                entities.append(entity)

        if skipped:
            self._logger.info(
                "Skipped %s writable entities from the polling configuration because polling is disabled",
                skipped,
            )

        if len(entities) > 0:
            try:
                await self.producer.read_request(entities, retry_mode=True)
                await self._inc_stat("packets_requested", len(entities))
            except (ConnectionResetError, BrokenPipeError, OSError) as e:
                self._logger.warning(f"TCP connection lost while requesting writable entities: {e}")
            except Exception as e:
                self._logger.error(f"Unexpected error while requesting writable entities: {e}")
                self._logger.error(traceback.format_exc())
        
        self._logger.info("Requesting all writable entities completed")
                    
    async def make_default_request_packet(self, poller):
        schedule_seconds = self.parse_time_string(poller['schedule'])
        self._logger.info(f"Setting up Poller {poller['name']} every {schedule_seconds} seconds")
        message_list = (self.polling_yaml.get('groups') or {}).get(poller['name'], [])

        try:
            while self.running:
                try:
                    await self.producer.read_request(message_list, retry_mode=True)
                    await self._inc_stat("packets_requested")
                except (ConnectionResetError, BrokenPipeError, OSError) as e:
                    self._logger.warning(f"Polling '{poller['name']}': TCP connection lost: {e}")
                    break  # raus aus Poller Task – wird neu gestartet vom Reconnect-Loop
                except Exception as e:
                    self._logger.error(f"Polling '{poller['name']}': Unexpected error")
                    self._logger.error(f"Error: {e}")
                    self._logger.error(traceback.format_exc())

                await asyncio.sleep(schedule_seconds)
                self._logger.debug(f"Refreshed Poller {poller['name']}")
        except asyncio.CancelledError:
            self._logger.info(f"Polling '{poller['name']}' task cancelled")

    def parse_time_string(self, time_str: str) -> int:
        match = re.match(r'^(\d+)([smh])$', time_str.strip(), re.IGNORECASE)
        if not match:
            raise ValueError("Invalid time format. Use '10s', '10m', or '10h'.")
        
        value, unit = int(match.group(1)), match.group(2).lower()
        
        conversion_factors = {
            's': 1,   # seconds
            'm': 60,  # minutes
            'h': 3600 # hours
        }
    
        return value * conversion_factors[unit]

    async def _tcp_read(self, reader: asyncio.StreamReader):
        self._logger.info("Starting TCP read task")
        prev_byte = 0
        packet_started = False
        data = bytearray()
        packet_size = 0
        try:
            while self.running:
                try:
                    chunk = await asyncio.wait_for(reader.read(4096), timeout=30)
                except asyncio.TimeoutError:
                    self._logger.warning("TCP read: No data received for 30 s, assuming dead connection")
                    break
                if not chunk:
                    self._logger.warning("TCP read: Connection closed by remote")
                    break  # Verbindung beendet

                for current_byte in chunk:
                    if packet_started:
                        data.append(current_byte)
                        if len(data) == 3:
                            packet_size = ((data[1] << 8) | data[2]) + 2

                        if packet_size <= len(data):
                            await self._inc_stat("packets_read")
                            if current_byte == 0x34:
                                self.process_buffer(data)
                            else:
                                self._logger.debug("Packet does not end properly, skip it...")

                            data = bytearray()
                            packet_started = False

                    if current_byte == 0x00 and prev_byte == 0x32 and not packet_started:
                        packet_started = True
                        data = bytearray((prev_byte, current_byte))

                    prev_byte = current_byte
        except asyncio.CancelledError:
            self._logger.info("TCP read task cancelled")
            raise
        except Exception as e:
            self._logger.error(f"Error in TCP read loop: {e}")
            self._logger.error(traceback.format_exc())

            #await asyncio.sleep(0.01)  # Short break to reduce CPU load

        self._logger.info("TCP connection closed, EHS Sentinel integration terminated")

    async def _packet_worker(self):
        while self.running:
            try:
                buffer = await self._packet_queue.get()
                try:
                    started = time.monotonic()
                    await self.process_packet(buffer)
                    duration = time.monotonic() - started
                    if duration > EHS_PACKET_SLOW_DEBUG_SECONDS:
                        self._logger.debug("process_packet took %.2f s", duration)
                except Exception:
                    self._logger.exception("Error in packet worker")
                finally:
                    self._packet_queue.task_done()
            except asyncio.CancelledError:
                break

    def _warn_packet_queue(self, qsize, dropped=False):
        now = asyncio.get_running_loop().time()
        if dropped:
            self._dropped_packets += 1
            if self._dropped_packets == 1 or self._dropped_packets % 100 == 0:
                self._logger.warning(
                    "Packet-Queue voll (%s/%s), insgesamt %s Pakete verworfen",
                    qsize,
                    EHS_PACKET_QUEUE_MAXSIZE,
                    self._dropped_packets,
                )
            return

        if (
            self._last_packet_queue_warning is not None
            and now - self._last_packet_queue_warning < EHS_PACKET_QUEUE_WARN_INTERVAL
        ):
            return

        self._last_packet_queue_warning = now
        self._logger.warning(
            "Packet-Queue zu %s/%s belegt!",
            qsize,
            EHS_PACKET_QUEUE_MAXSIZE,
        )

    def process_buffer(self, buffer):
        if buffer and len(buffer) > 14:
            for i in range(0, len(buffer)):
                if buffer[i] == 0x32:
                    if len(buffer) - i > 14:
                        try:
                            self._packet_queue.put_nowait(bytes(buffer[i:]))
                        except asyncio.QueueFull:
                            self._warn_packet_queue(self._packet_queue.qsize(), dropped=True)
                            return

                        qsize = self._packet_queue.qsize()
                        if qsize >= EHS_PACKET_QUEUE_MAXSIZE * EHS_PACKET_QUEUE_WARN_THRESHOLD:
                            self._warn_packet_queue(qsize)
                    else:
                        self._logger.debug(f"Packet too short, skip processing: {len(buffer)}")
                    break

    async def process_packet(self, buffer):
        try:
            nasa_packet = NASAPacket()
            nasa_packet.parse(buffer)
            self._logger.debug(f"Received Packet: {nasa_packet}")
            if nasa_packet.packet_source_address_class in (AddressClassEnum.Outdoor, AddressClassEnum.Indoor):
                if self.indoor_address is None and nasa_packet.packet_source_address_class == AddressClassEnum.Indoor:
                    self.indoor_address = {'class': nasa_packet.packet_source_address_class.value, 'channel': nasa_packet.packet_source_channel, 'address': nasa_packet.packet_source_address}
                    self._logger.info(f"Auto-detected Indoor Unit Address: {self.indoor_address['class']:02X}.{self.indoor_address['channel']:02X}.{self.indoor_address['address']:02X}")
                if self.outdoor_address is None and nasa_packet.packet_source_address_class == AddressClassEnum.Outdoor:
                    self.outdoor_address = {'class': nasa_packet.packet_source_address_class.value, 'channel': nasa_packet.packet_source_channel, 'address': nasa_packet.packet_source_address}
                    self._logger.info(f"Auto-detected Outdoor Unit Address: {self.outdoor_address['class']:02X}.{self.outdoor_address['channel']:02X}.{self.outdoor_address['address']:02X}")
                
                # Schreibe Packet logs
                self._log_packet(" ".join(f"{b:02X}" for b in buffer))

                # verarbeite die Nachricht
                await self.processor.process_message(nasa_packet)
                
            elif self.extended_logging:
                await self._inc_stat("packets_processed_not_indoor_outdoor")
                if( nasa_packet.packet_source_address_class == AddressClassEnum.WiFiKit and all([tmpmsg.packet_message==0 for tmpmsg in nasa_packet.packet_messages])):
                    pass
                else:
                    self._logger.info(f"[extended_logging] Packet from {nasa_packet.packet_source_address_class} \n {nasa_packet}")
            else:
                await self._inc_stat("packets_processed_not_indoor_outdoor")
                self._logger.debug(f"Packet not from Outdoor/Indoor Unit: {nasa_packet}")
            await self._inc_stat("packets_processed")
        except Exception as e:
            if self.extended_logging:
                self._logger.warning(f"Error while processing the Packet: {e}")
                self._logger.warning(f"                  Complete Packet: {[hex(x) for x in buffer]}")
                self._logger.warning(traceback.format_exc())

    def is_valid_rawvalue(self, rawvalue: bytes) -> bool:
        return all(0x20 <= b <= 0x7E or b in (0x00, 0xFF) for b in rawvalue)

    async def determine_value(self, rawvalue, msgname, packet_message_type):
        nasa_repo = self.nasa_repo
        if packet_message_type == 3:
            return decode_structure(rawvalue, nasa_repo[msgname].get('decode'))
        else:
            if 'arithmetic' in nasa_repo[msgname]:
                arithmetic = nasa_repo[msgname]['arithmetic'].replace("value", 'packed_value')
            else:
                arithmetic = ''
            packed_value = int.from_bytes(
                rawvalue, byteorder='big', signed=nasa_repo[msgname].get('signed', True)
            )
            if len(arithmetic) > 0:
                try:
                    value = eval(arithmetic)
                except Exception:
                    value = packed_value
            else:
                value = packed_value
            value = round(value, 3)
            if 'type' in nasa_repo[msgname]:
                if nasa_repo[msgname]['type'] == 'ENUM':
                    if 'enum' in nasa_repo[msgname]:
                        value = nasa_repo[msgname]['enum'][int.from_bytes(rawvalue, byteorder='big')]
                    else:
                        value = f"Unknown enum value: {value}"
        return value
    
    async def _start_log_task(self):
        """Startet die tasks zum loggen der Diagnostic Task."""
        while self.running:
            await self._log_task_stats()
            await asyncio.sleep(60)

    async def _log_task_stats(self):
        """Loggt die Anzahl der Sentinel tasks sowie die Tasks selbst, außerdem die Queue-Größe und einige Statistiken."""
        try:
            tasks = [t for t in asyncio.all_tasks() if "EHSSentinelCoordinator" in str(t.get_coro())]
            total = len(tasks)
            # collect top coroutine names
            coro_counts = {}
            for t in tasks:
                try:
                    coro = t.get_coro()
                    name = getattr(coro, "__qualname__", repr(coro))
                except Exception:
                    name = repr(t)
                coro_counts[name] = coro_counts.get(name, 0) + 1
            top = sorted(coro_counts.items(), key=lambda x: x[1], reverse=True)[:5]
            self._logger.info(
                "[EHS-Sentinel Diagnostics] Task Overview: tasks=%s top=%s",
                total,
                top,
            )
            self._logger.info(f"[EHS-Sentinel Diagnostics] Current Packet Queue Size: {self._packet_queue.qsize()}")
            async with self._stats_lock:
                stats_snapshot = dict(self.stats)
            self._logger.info(
                "[EHS-Sentinel Diagnostics] MessageCounters: read=%s processed=%s not_from_indoor/outdoor=%s requested=%s",
                stats_snapshot["packets_read"],
                stats_snapshot["packets_processed"],
                stats_snapshot["packets_processed_not_indoor_outdoor"],
                stats_snapshot["packets_requested"],
            )
        except Exception:
            self._logger.exception("Error while collecting diagnostics")
