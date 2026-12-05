"""Image provider selection. IMAGE_PROVIDER=openai (default) or comfyui."""
import logging
import os

log = logging.getLogger(__name__)


def image_provider():
    value = os.getenv('IMAGE_PROVIDER', 'openai').strip().lower() or 'openai'
    if value not in ('openai', 'comfyui'):
        raise ValueError('IMAGE_PROVIDER must be openai or comfyui')
    return value


def image_model():
    """Model name used in cache keys and logs."""
    if image_provider() == 'comfyui':
        from .comfyui import model_name
        return model_name()
    return os.getenv('OPENAI_IMAGE_MODEL', 'gpt-image-2')


def provider_configured():
    """True when live generation can be attempted (key present for OpenAI, URL set for ComfyUI)."""
    if image_provider() == 'comfyui':
        return bool(os.getenv('COMFYUI_URL'))
    return bool(os.getenv('OPENAI_API_KEY'))


def make_client(timeout):
    """Create a client owned by the caller (it must `await client.close()`); None when not configured."""
    if not provider_configured():
        return None
    if image_provider() == 'comfyui':
        from .comfyui import ComfyUIClient
        log.info('image provider=comfyui url=%s', os.environ['COMFYUI_URL'])
        return ComfyUIClient(os.environ['COMFYUI_URL'], timeout=timeout)
    from openai import AsyncOpenAI
    return AsyncOpenAI(timeout=timeout, max_retries=0)
