"""Administrator-assigned computer labels for independently authorized installations."""

from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cloud_memory_hub.events import canonical_uuid
from cloud_memory_hub.remote_access import AccessError, NamedResource


class ComputerAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    expected_computer_id: str | None = Field(strict=True)
    computer_id: str | None = Field(strict=True)
    new_computer: NamedResource | None = None

    @field_validator("expected_computer_id", "computer_id")
    @classmethod
    def validate_computer_id(cls, value):
        return canonical_uuid(value) if value is not None else None

    @model_validator(mode="after")
    def validate_target(self):
        if self.computer_id is not None and self.new_computer is not None:
            raise ValueError("ambiguous_computer_assignment")
        return self


class ComputerInventory:
    def __init__(self, access):
        self.access = access
        tables = {"cmh_computers", "cmh_computer_assignments"}
        with access._connection(writing=True) as db:
            present = {
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name IN ('cmh_computers','cmh_computer_assignments')"
                )
            }
            if not present:
                db.execute(
                    "CREATE TABLE cmh_computers (computer_id TEXT PRIMARY KEY, "
                    "display_name TEXT NOT NULL UNIQUE)"
                )
                db.execute(
                    "CREATE TABLE cmh_computer_assignments ("
                    "device_id TEXT PRIMARY KEY REFERENCES devices(device_id), "
                    "computer_id TEXT NOT NULL REFERENCES cmh_computers(computer_id))"
                )
            elif present != tables:
                raise AccessError("computer_inventory_unrecognized", 503)
            db.execute("SELECT computer_id,display_name FROM cmh_computers LIMIT 0")
            db.execute("SELECT device_id,computer_id FROM cmh_computer_assignments LIMIT 0")

    def list(self):
        with self.access._connection() as db:
            assignments = dict(
                db.execute("SELECT device_id,computer_id FROM cmh_computer_assignments")
            )
            return {
                "devices": [
                    {**device, "computer_id": assignments.get(device["device_id"])}
                    for device in self.access._list_devices(db)
                ],
                "computers": [
                    dict(row)
                    for row in db.execute(
                        "SELECT computer_id,display_name FROM cmh_computers "
                        "ORDER BY display_name,computer_id"
                    )
                ],
            }

    def assign(self, device_id: str, request: ComputerAssignment):
        with self.access._connection(writing=True) as db:
            row = db.execute(
                "SELECT status,computer_id FROM devices "
                "LEFT JOIN cmh_computer_assignments USING(device_id) WHERE device_id=?",
                (device_id,),
            ).fetchone()
            if row is None:
                raise AccessError("device_not_found", 404)
            if row["status"] != "active":
                raise AccessError("device_revoked", 409)
            current = row["computer_id"]
            target = request.computer_id
            if request.new_computer is not None:
                name = request.new_computer.display_name
                existing = db.execute(
                    "SELECT computer_id FROM cmh_computers WHERE display_name=?", (name,)
                ).fetchone()
                if existing is not None:
                    if existing["computer_id"] == current:
                        return {"device_id": device_id, "computer_id": current}
                    raise AccessError("computer_name_in_use", 409)
                if current != request.expected_computer_id:
                    raise AccessError("computer_assignment_changed", 409)
                target = str(uuid4())
                db.execute("INSERT INTO cmh_computers VALUES (?,?)", (target, name))
            elif current == target:
                return {"device_id": device_id, "computer_id": current}
            elif current != request.expected_computer_id:
                raise AccessError("computer_assignment_changed", 409)
            elif (
                target is not None
                and not db.execute(
                    "SELECT 1 FROM cmh_computers WHERE computer_id=?", (target,)
                ).fetchone()
            ):
                raise AccessError("computer_not_found", 404)

            if target is None:
                db.execute("DELETE FROM cmh_computer_assignments WHERE device_id=?", (device_id,))
            else:
                db.execute(
                    "INSERT INTO cmh_computer_assignments VALUES (?,?) "
                    "ON CONFLICT(device_id) DO UPDATE SET computer_id=excluded.computer_id",
                    (device_id, target),
                )
            return {"device_id": device_id, "computer_id": target}
