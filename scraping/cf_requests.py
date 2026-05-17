import requests
from scraping.config import CF_PUBLIC_KEY, CF_SECRET_KEY
from random import randint
from time import time_ns
from hashlib import sha512
import json


"""
Example usage: request_with_auth('contest.standings', 'contestId=566')
"""
def request_with_auth(endpoint: str, params: str) -> requests.Response:
    time_s = time_ns() // 10**9
    rand = f'{randint(0, 999999):0>6}'
    
    hash = sha512()
    hash.update(
        (f'{rand}/{endpoint}?apiKey={CF_PUBLIC_KEY}'
                  f'&{params}&time={time_s}#{CF_SECRET_KEY}'
                  ).encode())
    hash = hash.hexdigest()
    
    request_str = (f'https://codeforces.com/api/{endpoint}?'
                   f'{params}&apiKey={CF_PUBLIC_KEY}&time={time_s}&apiSig={rand}{hash}')
    
    return requests.get(request_str)


def request_without_auth(endpoint: str, params: str) -> requests.Response:
    return requests.get(f'https://codeforces.com/api/{endpoint}?{params}')


def get_ratedlist():
    r = request_with_auth('user.ratedList', 'activeOnly=true&includeRetired=false')
    
    json_content = r.json()

    with open('ratedlist.json', 'w') as f:
        json.dump(json_content, f)


# def get_userrating():





if __name__ == '__main__':
    get_ratedlist()

