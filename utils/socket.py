import os
import socketio

async def sio() -> socketio.AsyncClient:
    sio = socketio.AsyncClient(
        reconnection=True,
        reconnection_attempts=1,
        reconnection_delay=1,
        logger=False,
        engineio_logger=False,
    )

    url = os.getenv("AI_SIO")
    token = os.getenv("AI_AUTH_TOKEN")
    namespace = os.getenv("AI_SIO_NAMESPACE", "/")
    socketio_path = os.getenv("AI_SIO_PATH", "socket.io")

    await sio.connect(
        url,
        # auth={"token": token} if token else None,
        # transports=["websocket"],
        wait_timeout=10,
        socketio_path=socketio_path,
        namespaces=[namespace] if namespace else None,
        headers={"Authorization": f"Bearer {token}"} if token else None,
    )
    print("[Socket] Connected.")

    return sio