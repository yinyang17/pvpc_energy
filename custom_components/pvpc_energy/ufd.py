import datetime
import time
import re
import aiohttp
import random
import logging
import asyncio
from .gmailOtpReader import GmailOTPReader


_LOGGER = logging.getLogger(__name__)

class UFD:
    User = None
    Password = None
    GmailOtpAccount = None
    GmailOtpAppPassword = None
    ufd_headers = None
    ufd_header_names = ['"X-Appclientid"', 'client_id', 'client_secret', '"X-Application"', '"X-Appversion"', '"X-AppClientSecret"', '"Content-Type"', '"Content-Encoding"', '"Access-Control-Allow-Origin"', '"Access-Control-Allow-Headers"']
    token = None
    session = None
    userId = '0'
    sequence = -1
    rand = ''
    nif = ''
    cups = ''
    power_high = 0
    power_low = 0
    web_url = 'https://areaprivada.ufd.es'
    login_url = "https://mapi.ufd.es/ufd-cdi-exp-pds/api/pds/ufd/v1.0/login"
    supplypoints_url = "https://mapi.ufd.es/ufd-cdi-exp-pds/api/pds/ufd/v1.0/supplypoints?filter=documentNumber::{nif}"
    billingPeriods_url = "https://mapi.ufd.es/ufd-cdi-exp-pds/api/pds/ufd/v1.0/billingPeriods?filter=cups::{cups}%7CstartDate::{start_date}%7CendDate::{end_date}"
    consumptions_url = "https://mapi.ufd.es/ufd-cdi-exp-pds/api/pds/ufd/v1.0/consumptions?filter=nif::{nif}%7Ccups::{cups}%7CstartDate::{start_date}%7CendDate::{end_date}%7Cgranularity::H%7Cunit::K%7Cgenerator::0%7CisDelegate::N%7CisSelfConsumption::0%7CmeasurementSystem::O"

    NO_NEW_BILLS = "No existen facturas en el periodo"
    OTP_EMAIL_SUBJECT = "UFD"
    OTP_EMAIL_BODY = "Tu código de seguridad es {otp_code}"    

    X_APPCLIENT = 'ACUFDW'
    client_headers = None
    CLIENTS = [
        {
            'sec-ch-ua': '"Google Chrome";v="159", "Not/A)Brand";v="8", "Chromium";v="159"',
            'sec-ch-ua-platform': '"macOS"',
            'sec-ch-ua-mobile': '?0',
            'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36'
        },
        {
            'sec-ch-ua': '"Brave";v="159", "Not/A)Brand";v="8", "Chromium";v="159"',
            'sec-ch-ua-platform': '"Android"',
            'sec-ch-ua-mobile': '?1',
            'user-agent': 'Mozilla/5.0 (Linux; Android 16; Pixel 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Mobile Safari/537.36'
        },
        {
            'sec-ch-ua': '"Brave";v="159", "Not/A)Brand";v="8", "Chromium";v="159"',
            'sec-ch-ua-platform': '"iOS"',
            'sec-ch-ua-mobile': '?1',
            'user-agent': 'Mozilla/5.0 (Linux; Android 16; Pixel 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Mobile Safari/537.36'
        },
        {
            'sec-ch-ua': '"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36"',
            'sec-ch-ua-platform': '"Windows"',
            'sec-ch-ua-mobile': '?0',
            'user-agent': 'Mozilla/5.0 (Linux; Android 16; Pixel 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Mobile Safari/537.36'
        }
    ]

    async def getSession():
        if UFD.session is None or UFD.session.closed:
            UFD.session = aiohttp.ClientSession()
            UFD.client_headers = random.choice(UFD.CLIENTS)
        return UFD.session

    async def getUfdHeaders(session):
        attempt = 1
        while UFD.ufd_headers is None and attempt <=3:
            headers = UFD.client_headers | {
                'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
                'accept-language': 'es-ES,es;q=0.9,en;q=0.8,fr;q=0.7,pl;q=0.6',
                'priority': 'u=0, i',
                'sec-fetch-dest': 'document',
                'sec-fetch-mode': 'navigate',
                'sec-fetch-site': 'none',
                'sec-fetch-user': '?1',
                'upgrade-insecure-requests': '1'
            }
            resp = await session.get(UFD.web_url, headers=headers, ssl=False)
            if resp.status == 200:
                html = await resp.text()
                js_match = re.search(r'src="(/static/js/main\.[0-9a-f]+\.chunk\.js)"', html)
                if js_match:
                    js_url = f"{UFD.web_url}{js_match.group(1)}"
                    headers = UFD.client_headers | {
                        'Referer': UFD.web_url
                    }
                    resp = await session.get(js_url, headers=headers, ssl=False)
                    if resp.status == 200:
                        js = await resp.text()
                        UFD.ufd_headers = {'x-appclient': UFD.X_APPCLIENT}
                        for ufd_header_name in UFD.ufd_header_names:
                            match = re.search(rf'{ufd_header_name}:"(.*?)"', js)
                            if match:
                                UFD.ufd_headers[ufd_header_name.strip('"').lower()] = match.group(1)
                        _LOGGER.debug(f"UFD.getUfdHeaders: ufd_headers={UFD.ufd_headers}")
                    else:
                        text = await resp.text()
                        _LOGGER.error(f"Error getting {js_url}: status_code: {resp.status}, response: {text}")
                else:
                    _LOGGER.error(f"No se encuentra main.js: html: {html}")
            else:
                text = await resp.text()
                _LOGGER.error(f"Error getting {UFD.web_url}: status_code: {resp.status}, response: {text}")
            if UFD.ufd_headers is None:
                UFD.client_headers = random.choice(UFD.CLIENTS)
                attempt += 1
                await asyncio.sleep(5)
                _LOGGER.debug(f"UFD.getUfdHeaders: attempt={attempt}")

        return UFD.ufd_headers

    def getMessageId():
        if UFD.rand == '':
            randChars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
            for x in range(15):
                UFD.rand = UFD.rand + randChars[random.randint(0, len(randChars) - 1)]
        UFD.sequence += 1
        return f"{UFD.userId}/{UFD.rand}/{UFD.sequence}"

    async def getHeaders(session, renew=False):
        if renew == True:
            UFD.token = None
            UFD.ufd_headers = None
            UFD.sequence = -1

        headers = UFD.client_headers | {
            'accept': '*/*',
            'accept-language': 'es-ES,es;q=0.9,en;q=0.8,fr;q=0.7,pl;q=0.6',
            'origin': 'https://areaprivada.ufd.es',
            'priority': 'u=1, i',
            'referer': 'https://areaprivada.ufd.es/',
            'sec-fetch-dest': 'empty',
            'sec-fetch-mode': 'cors',
            'sec-fetch-site': 'same-site',
            'x-messageid': UFD.getMessageId()
        }
        headers = headers | await UFD.getUfdHeaders(session)

        if UFD.token is None:
            reader = GmailOTPReader(UFD.GmailOtpAccount, UFD.GmailOtpAppPassword, UFD.OTP_EMAIL_SUBJECT, UFD.OTP_EMAIL_BODY)
            reader.mark_existing_as_read()

            payload = {'user': UFD.User, 'password': UFD.Password}
            resp = await session.post(UFD.login_url, headers=headers, json=payload, ssl=False)
            if resp.status == 200:
                otp = await reader.wait_for_otp()
                if otp:
                    payload = {'user': UFD.User, 'password': UFD.Password, 'mfa_code': otp}
                    async with session.post(UFD.login_url, headers=headers, json=payload, ssl=False) as resp:
                        response = await UFD.checkResponse(resp)
                        if response is not None:
                            UFD.userId = response['user']['userId']
                            UFD.token = response['accessToken']
                            UFD.nif = response['user']['documentNumber']
                            headers['Authorization'] = f"Bearer {UFD.token}"
                            headers['x-messageid'] = UFD.getMessageId()
                            _LOGGER.debug(f"UFD.getHeaders: headers={headers}")
                        else:
                            _LOGGER.error("UFD login failed")
                            return None
        else:
            headers['Authorization'] = f"Bearer {UFD.token}"
        return headers
    
    async def getResponse(session, url, headers):
        response = None
        async with session.get(url, headers=headers, ssl=False) as resp:
            if resp.status == 401:
                _LOGGER.debug(f"Unauthorized: {resp.status}")
                await asyncio.sleep(5)
                headers = await UFD.getHeaders(session, True)
                async with session.get(url, headers=headers, ssl=False) as resp:
                    response = await UFD.checkResponse(resp)
            else:
                response = await UFD.checkResponse(resp)
        return response
    
    async def checkResponse(resp):
        response = None
        if resp.status == 200:
            response = await resp.json()
            if response['result']['codResult'] != '0000':
                _LOGGER.error(f"codResult: {response['result']['codResult']}, response: {response['result']['msgResult']}")
                if response['result']['codResult'] == '1004':
                    response = None
        else:
            text = await resp.text()
            if UFD.NO_NEW_BILLS in text:
                _LOGGER.debug(f"UFD.billingPeriods: NO_NEW_BILLS")
            else:
                _LOGGER.error(f"status_code: {resp.status}, response: {text}")
        return response
    
    async def consumptions(start_date, end_date):
        _LOGGER.debug(f"START - UFD.consumptions(start_date={start_date.isoformat()}, end_date={end_date.isoformat()})")

        result = None
        session = await UFD.getSession()
        headers = await UFD.getHeaders(session)
        url = UFD.consumptions_url.format(nif=UFD.nif, cups=UFD.cups, start_date=start_date.strftime('%d/%m/%Y'),
                                            end_date=end_date.strftime('%d/%m/%Y'))
        _LOGGER.info(f"UFD.get_consumptions(start_date={start_date.isoformat()}, end_date={end_date.isoformat()})")
        response = await UFD.getResponse(session, url, headers)
        if response is not None:
            result = {}
            if 'items' in response:
                for dayConsumption in response['items']:
                    if len(dayConsumption['consumptions']['items']) >= 23:
                        # El formato de las fechas varia entre:
                        #   "periodStartDate": "2025-12-03T00:00:00.000+01:00",
                        #   "hour": "1",
                        #   "consumptionDate": "2025-12-03T00:00:00.000+01:00",
                        # y
                        #   "periodStartDate": "03/12/2025",
                        #   "hour": "1",
                        #   "consumptionDate": "03/12/2025",
                        if len(dayConsumption['periodStartDate']) == 10:
                            if start_date <= datetime.datetime.strptime(dayConsumption['periodStartDate'], '%d/%m/%Y').date() <= end_date:
                                for hourConsumption in dayConsumption['consumptions']['items']:
                                    hour = int(hourConsumption['hour'])
                                    if len(dayConsumption['consumptions']['items']) == 23 and hour == 3:
                                        # Si se adelanta la hora, la hora 3 de la respuesta es el consumo de de 1 a 2
                                        hour = 2
                                    result[int(time.mktime(time.strptime(f"{dayConsumption['periodStartDate']} {(hour - 1):02}", '%d/%m/%Y %H')))] = {
                                        'value': float(hourConsumption['consumptionValue'].replace(',','.')),
                                        'reading_type': hourConsumption['readingType']
                                    }
                        else:
                            if start_date <= datetime.datetime.fromisoformat(dayConsumption['periodStartDate']).date() <= end_date:
                                for hourConsumption in dayConsumption['consumptions']['items']:
                                    result[int(datetime.datetime.fromisoformat(hourConsumption['consumptionDate']).timestamp())] = {
                                        'value': float(hourConsumption['consumptionValue'].replace(',','.')),
                                        'reading_type': hourConsumption['readingType']
                                    }

        _LOGGER.debug(f"END - UFD.consumptions: len(result)={'None' if result is None else len(result)}")
        return result
    
    async def billingPeriods(start_date, end_date):
        _LOGGER.debug(f"START - UFD.billingPeriods(start_date={start_date.isoformat()}, end_date={end_date.isoformat()})")
        result = []
        session = await UFD.getSession()
        headers = await UFD.getHeaders(session)
        url = UFD.billingPeriods_url.format(cups=UFD.cups, start_date=start_date.strftime('%d/%m/%Y'), end_date=end_date.strftime('%d/%m/%Y'))
        response = await UFD.getResponse(session, url, headers)
        if response is not None and 'billingPeriods' in response and 'items' in response['billingPeriods']:
            if len(response['billingPeriods']['items']) > 0:
                supplyPoints = await UFD.supplyPoints()
                if UFD.cups in supplyPoints.keys():
                    UFD.power_high = supplyPoints[UFD.cups]['power_high']
                    UFD.power_low = supplyPoints[UFD.cups]['power_low']
            for billing_period in response['billingPeriods']['items']:
                period_start_date = datetime.date.fromisoformat(billing_period['periodStartDate'])
                period_end_date = datetime.date.fromisoformat(billing_period['periodEndDate'])
                result.append({'start_date': period_start_date, 'end_date': period_end_date, 'power_high': UFD.power_high, 'power_low': UFD.power_low})                        
        _LOGGER.debug(f"END - UFD.billingPeriods: len(result)={len(result)}")
        return result

    async def supplyPoints():
        _LOGGER.debug(f"START - UFD.supplypoints()")
        result = {}
        session = await UFD.getSession()
        headers = await UFD.getHeaders(session)
        url = UFD.supplypoints_url.format(nif=UFD.nif)
        response = await UFD.getResponse(session, url, headers)
        if response is not None:
            _LOGGER.debug(f"response={response}")
            for supplyPoint in response['supplyPoints']['items']:
                if supplyPoint['power1'] != '' and supplyPoint['power2'] != '':
                    result[supplyPoint['cups']] = {
                        'cups': supplyPoint['cups'],
                        'power_high': float(supplyPoint['power1']),
                        'power_low': float(supplyPoint['power2']),
                        'zip_code': supplyPoint['address']['zipCode'],
                        'contract_start_date': supplyPoint['contractStartDate']
                    }
                    _LOGGER.debug(f"cups={supplyPoint['cups']}, power_high={float(supplyPoint['power1'])}, power_low={float(supplyPoint['power2'])}, contract_start_date={supplyPoint['contractStartDate']}")
        _LOGGER.debug(f"END - UFD.supplypoints()")
        return result