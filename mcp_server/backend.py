import os
from urllib.parse import urlsplit

import httpx


class BackendError(Exception):
	pass


def backend_settings():
	token = os.environ.get('EXAMOR_MCP_TOKEN', '')
	if not token:
		raise BackendError('MCP token is not configured')
	url = os.environ.get('EXAMOR_API_URL', 'http://127.0.0.1:51717')
	try:
		parts = urlsplit(url)
		port = parts.port
	except ValueError:
		raise BackendError('Invalid backend address') from None
	if (parts.scheme != 'http' or parts.hostname not in ('127.0.0.1', 'localhost', '::1')
			or parts.username is not None or parts.password is not None
			or parts.path not in ('', '/') or parts.query or parts.fragment
			or (port is not None and not 1 <= port <= 65535)):
		raise BackendError('Backend address must be a local HTTP origin')
	return url.rstrip('/'), token


async def read_backend(path: str, params: dict | None = None):
	base_url, token = backend_settings()
	try:
		async with httpx.AsyncClient(timeout=10, trust_env=False, follow_redirects=False) as client:
			response = await client.get(base_url + path, params=params, headers={'Authorization': f'Bearer {token}'})
	except (httpx.HTTPError, ValueError):
		raise BackendError('Cannot connect to the backend') from None
	if response.status_code in (401, 403):
		raise BackendError('Backend authentication failed')
	if response.status_code == 404:
		raise BackendError('Note not found')
	if response.status_code == 422:
		raise BackendError('Invalid request')
	if response.status_code == 503:
		raise BackendError('Backend MCP API is not configured')
	if response.status_code != 200:
		raise BackendError('Backend request failed')
	try:
		data = response.json()
	except ValueError:
		raise BackendError('Invalid backend response') from None
	if not isinstance(data, dict):
		raise BackendError('Invalid backend response')
	return data
