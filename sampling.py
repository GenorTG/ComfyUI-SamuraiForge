"""The writer model's sampling: each maker's own values, and one setting that moves only the temperature.

Gemma 4 and Bielik: their model cards. Every other local writer is a Qwen: the Qwen 3.8 card, thinking and instruct mode.
"""
CREATIVITY = {"low": -.3, "normal": 0.0, "high": .2}
# an API provider's own values are its normal; only a chosen low or high sends a temperature
API_TEMPERATURE = {"low": .5, "high": 1.0}


def official(model, thinking, creativity="normal"):
    if "gemma" in str(model).lower():
        values = {"temperature": 1.0, "top_p": .95, "top_k": 64, "presence_penalty": 0.0}
    elif "bielik" in str(model).lower():
        values = {"temperature": .3, "top_p": .95, "top_k": 40, "presence_penalty": 0.0}
    elif thinking:
        values = {"temperature": 1.0, "top_p": .95, "top_k": 20, "presence_penalty": 0.0}
    else:
        values = {"temperature": .7, "top_p": .8, "top_k": 20, "presence_penalty": 1.5}
    values["temperature"] = max(.1, round(values["temperature"] + CREATIVITY[creativity], 2))
    return values


def llama(model, thinking, creativity="normal"):
    """The same for llama-cpp-python, which fills what is left out with its own filters (min_p .05): those are switched off here."""
    return {**official(model, thinking, creativity), "min_p": 0.0, "repeat_penalty": 1.0}
