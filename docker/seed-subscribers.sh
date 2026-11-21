#!/usr/bin/env bash
set -euo pipefail

db_uri='mongodb://db.open5gs.org/open5gs'
key='00000000000000000000000000000000'
opc='00000000000000000000000000000000'

subscriber_state() {
    local imsi="$1"
    local sd="$2"
    mongosh --quiet "$db_uri" --eval "
        const subscriber = db.subscribers.findOne({imsi: '$imsi'});
        if (!subscriber) {
            print('missing');
        } else {
            const matches = Array.isArray(subscriber.slice) && subscriber.slice.some(item =>
                item.sst === 1 && item.sd === '$sd' &&
                Array.isArray(item.session) &&
                item.session.some(session => session.name === 'internet'));
            const security = subscriber.security || {};
            print(matches && security.k === '$key' &&
                security.opc === '$opc' ? 'ready' : 'conflict');
        }
    "
}

ensure_subscriber() {
    local imsi="$1"
    local sd="$2"
    local state
    state="$(subscriber_state "$imsi" "$sd")"

    case "$state" in
        ready)
            echo "Subscriber $imsi is ready for slice $sd"
            ;;
        missing)
            bash /opt/open5gs-dbctl --db_uri="$db_uri" \
                add_ue_with_slice "$imsi" "$key" "$opc" internet 1 "$sd"
            test "$(subscriber_state "$imsi" "$sd")" = ready
            echo "Created subscriber $imsi for slice $sd"
            ;;
        *)
            echo "Subscriber $imsi exists with different credentials or slice; database unchanged" >&2
            return 1
            ;;
    esac
}

ensure_subscriber 001011234567891 000001
ensure_subscriber 001011234567892 000002
