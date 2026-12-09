"""Private v2 persistence, isolated from frozen v1 history tables and public DTOs."""
from sqlalchemy import MetaData, Table, Column, String, JSON, CheckConstraint

metadata=MetaData()
flow_runs=Table('campus_flow_v2_runs',metadata,
    Column('id',String,primary_key=True),Column('status',String,nullable=False),
    Column('config_json',JSON,nullable=False),Column('options_json',JSON,nullable=False),
    Column('states_json',JSON,nullable=False),Column('commands_json',JSON,nullable=False),
    Column('created_at',String,nullable=False),Column('ended_at',String,nullable=False),
    CheckConstraint("status IN ('completed','stopped')"))
