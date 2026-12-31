K_SCHEMA_VERSION = "2"

K_MAX_LITERAL_CHARS = 500

K_MAX_EQUIVALENT_CHARS = 500


def response_schema(task):
    english = {"type": ["string", "null"]}
    if task == "headword":
        senses = {
            "type": "array",
            "items": json_object(
                {
                    "meaning_id": {"type": "string"},
                    "description": {"type": "string"},
                    "equivalent": {
                        "type": ["string", "null"],
                        "minLength": 1,
                        "maxLength": K_MAX_EQUIVALENT_CHARS,
                    },
                }
            ),
        }
        english = {
            "oneOf": [
                {"type": "null"},
                senses,
                json_object(
                    {
                        "senses": senses,
                        "literal": {"type": ["string", "null"], "maxLength": K_MAX_LITERAL_CHARS},
                    }
                ),
            ]
        }
    return json_object(
        {
            "slots": {
                "type": "array",
                "items": json_object(
                    {
                        "id": {"type": "string"},
                        "en": english,
                        "reason": {"type": ["string", "null"]},
                    }
                ),
            }
        }
    )


def json_object(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
