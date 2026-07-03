import asyncio
import json
import uuid
import time
import websockets
from typing import Dict, List, Callable, Any

class WakewordDetectionClient:
    def __init__(self, port: int = 5050, host: str = '127.0.0.1'):
        self.port = port
        self.host = host
        self.ws = None
        self.session_id = str(uuid.uuid4())
        self.is_connected = False
        self._listeners: Dict[str, List[Callable]] = {}
        self._receive_task = None
        self._pending_requests: Dict[str, asyncio.Future] = {}

    def on(self, event: str, callback: Callable):
        if event not in self._listeners:
            self._listeners[event] = []
        self._listeners[event].append(callback)

    def remove_listener(self, event: str, callback: Callable):
        if event in self._listeners and callback in self._listeners[event]:
            self._listeners[event].remove(callback)

    def emit(self, event: str, *args, **kwargs):
        if event in self._listeners:
            for callback in self._listeners[event]:
                try:
                    if asyncio.iscoroutinefunction(callback):
                        asyncio.create_task(callback(*args, **kwargs))
                    else:
                        callback(*args, **kwargs)
                except Exception as e:
                    self.emit('error', Exception(f"Error in {event} handler: {e}"))

    async def connect(self):
        try:
            self.ws = await websockets.connect(f"ws://{self.host}:{self.port}")
            self.is_connected = True
            self.emit('connected')
            self._receive_task = asyncio.create_task(self._receive_loop())
        except Exception as e:
            self.emit('error', e)
            raise e

    async def _receive_loop(self):
        try:
            async for message in self.ws:
                try:
                    msg = json.loads(message)
                    self.handle_message(msg)
                except json.JSONDecodeError as e:
                    self.emit('error', Exception(f'Failed to parse message: {e}'))
        except websockets.exceptions.ConnectionClosed:
            self.is_connected = False
            self.emit('disconnected')
        except Exception as e:
            self.is_connected = False
            self.emit('error', e)
            self.emit('disconnected')

    def handle_message(self, msg: Dict[str, Any]):
        if not msg or 'type' not in msg:
            return

        correlation_id = msg.get('correlationId')
        
        if correlation_id:
            needs_ack = msg['type'] in ['wake', 'fatal_error', 'speech_start', 'speech_end', 'error']
            if needs_ack:
                self.send_ack(correlation_id)

            if correlation_id in self._pending_requests:
                self._pending_requests[correlation_id].set_result(msg.get('payload'))

        if msg['type'] == 'batch':
            events = msg.get('payload', {}).get('events', [])
            for evt in events:
                self.emit(evt.get('type'), evt.get('payload'))
        else:
            self.emit(msg['type'], msg.get('payload'))

    async def get_effective_config(self):
        correlation_id = str(uuid.uuid4())
        future = asyncio.get_event_loop().create_future()
        self._pending_requests[correlation_id] = future
        
        self.send({
            'type': 'diagnostics_request',
            'correlationId': correlation_id,
            'payload': {'type': 'effective_config'}
        })
        
        try:
            payload = await asyncio.wait_for(future, timeout=5.0)
            return payload.get('result')
        finally:
            self._pending_requests.pop(correlation_id, None)

    async def validate_profile(self, path: str):
        correlation_id = str(uuid.uuid4())
        future = asyncio.get_event_loop().create_future()
        self._pending_requests[correlation_id] = future
        
        self.send({
            'type': 'validate_profile',
            'correlationId': correlation_id,
            'payload': {'path': path}
        })
        
        try:
            payload = await asyncio.wait_for(future, timeout=5.0)
            return payload.get('result')
        finally:
            self._pending_requests.pop(correlation_id, None)

    def send_ack(self, correlation_id: str):
        self.send({
            'type': 'ack',
            'payload': {'correlationId': correlation_id}
        })

    def send(self, message_obj: Dict[str, Any]):
        if not self.is_connected or not self.ws:
            return

        envelope = {
            'type': message_obj.get('type', 'unknown'),
            'schemaVersion': 1,
            'timestamp': time.time(),
            'sessionId': self.session_id,
            'correlationId': message_obj.get('correlationId', str(uuid.uuid4())),
            'payload': message_obj.get('payload', {})
        }
        
        asyncio.create_task(self.ws.send(json.dumps(envelope)))

    async def disconnect(self):
        if self.ws:
            await self.ws.close()
            self.ws = None
            self.is_connected = False
            if self._receive_task:
                self._receive_task.cancel()
                self._receive_task = None
