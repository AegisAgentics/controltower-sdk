"""Create, update, and safely remove a ControlTower group with the public SDK."""

from __future__ import annotations

import os

from aegis_controltower import ControlTower


def main() -> None:
    """Create a group, optionally manage a configured member, and delete the group."""
    member_id = os.environ.get("AEGIS_MEMBER_USER_ID")
    with ControlTower() as client:
        group = client.groups.create("Incident responders", "Responders managed by the SDK")
        try:
            group = client.groups.update(group.id, description="Primary incident responders")
            print(f"Updated group: {group.id}")
            if member_id:
                client.groups.add_member(group.id, member_id)
                client.groups.remove_member(group.id, member_id)
        finally:
            client.groups.delete(group.id)


if __name__ == "__main__":
    main()
