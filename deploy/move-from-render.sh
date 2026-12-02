#!/bin/bash
# Copy every church's records from Render (or any PostgreSQL database) into this server's Ecclesia.
#
# On the new server, after install.sh has finished:
#   cd /opt/ecclesia && sudo bash deploy/move-from-render.sh 'postgres://...'
# using Render's "External Database URL" (Render -> ecclesia-db -> Connect -> External).
#
# This is the same as deploy/move-in.sh with that URL; see there for the details.
exec bash "$(dirname "$0")/move-in.sh" "$@"
