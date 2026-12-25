"""PLE websocket entry point."""
import taskbridge
from harness import Proofline


async def solve(session):
    return await Proofline(session).run()


if __name__ == "__main__":
    taskbridge.run(solve)
