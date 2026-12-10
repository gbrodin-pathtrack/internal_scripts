import pandas as pd
import numpy as np
from os import listdir
from os.path import isfile, join, splitext
import sys
import time

from parsers.parserSettings import setSetting
from parsers.parseGPS import parseGPSLine
from parsers.parsePressSingle import parsePressSingleLine
from parsers.parseAccel import parseAccelLine
from parsers.parseImmersionAccel import parseImmersionAccelLine
from parsers.parseEHSolar import parseEHSolarLine
from parsers.parseNavGPS import parseNavGPSLine
from parsers.parsePressureImmersion import parsePressureImmersionLine
from parsers.parseVedba import parseVeDBALine
from parsers.parsePressureSingleSemi import parsePressSingleSemiLine
from parsers.parseGPSHeartbeat import parseGPSHeartbeatLine
from parsers.parseMixed import parseMixedLine
from parsers.parseMagnetometer_Temp import parseMagnetometerLine_Temp
from parsers.parseDifferentialPressure import parseDifferentialPressureLine
from parsers.parseGPSLegring2026 import parseGPSLegring2026
from parsers.parseImmersion import parseImmersionLine
from parsers.parseMagnetometer import parseMagnetometerLine
from parsers.parseMagAccel import parseMagAccelLine

USE_PICKLE = False

UNSCRAMBLE = False

ATTACH_ID = False

USE_TAG_CONTACT_ID = False

ROOT = "./"

setSetting("DIV_TTF",10)

#add headers here without the UHF bit set, UHF bit will be extracted and handled the same for all header types
HEADERS = {0x90:parseGPSLine,
           0x92:parseGPSHeartbeatLine,
           0x94:parseGPSLine,
           0x96:parseGPSHeartbeatLine,
           0x98:parseNavGPSLine,
           0x9C:parseGPSLegring2026,
           0x9E:parseGPSLegring2026,
           0xA0:parseAccelLine,
           0xA2:parseAccelLine,
           0xA4:parseAccelLine,
           0xA6:parseAccelLine,
           0xA8:parseAccelLine,
           0xAA:parseAccelLine,
           0xAC:parseAccelLine,
           0xAE:parseAccelLine,
           0xB2:parsePressureImmersionLine,
           0xB4:parseDifferentialPressureLine,
           0xC0:parsePressSingleLine,
           0xC2:parsePressSingleSemiLine,
           0xD0:parseImmersionLine,
           0xD2:parseImmersionAccelLine,
           0xD6:parseMagnetometerLine_Temp,
           0xDA:parseVeDBALine,
           0xE0:parseEHSolarLine,
           0xE4:parseMixedLine,
           0xE6:parseMagnetometerLine,
           0xE8:parseMagAccelLine
           }

def byteArrFromLine(line : str):
    global UNSCRAMBLE
    if UNSCRAMBLE:
        words = line.split()
        return [int(words[(i*505) % 512]) for i in range(512)]
    else:
        return [int(byte) for byte in line.split()]

def parseDatFile(fileName : str):
    global UNSCRAMBLE
    global USE_TAG_CONTACT_ID
    print("Processing",fileName)
    start = time.time()

    if fileName.endswith(".dat"):
        LINE_OFFSET = 6
        #read every line from file, ignoring header lines and produce a list of np arrays of bytes
        with open(fileName, "r") as f:
            allLines = f.readlines()
            headerLines = [line for line in allLines if not line[:1].isdigit()]
            prevUnscramble = UNSCRAMBLE
            for line in headerLines:
                if "{enc}" in line:
                    UNSCRAMBLE = True
            byteLines = [
                np.array(byteArrFromLine(line))
                for line in allLines
                if line[:1].isdigit()
            ]
            UNSCRAMBLE = prevUnscramble
    else:
        LINE_OFFSET = 0
        USE_TAG_CONTACT_ID = True
        with open(fileName, 'rb') as f:
            fileHeader = f.read(16)
            lineLength = int.from_bytes(fileHeader[6:8], byteorder="little", signed=False)
            numBytesToData = int.from_bytes(fileHeader[12:14], byteorder="little", signed=False)
            checkA = 0
            checkB = 0
            for byte in fileHeader[:-2]:
                checkA += byte
                checkA &= 0xFF
                checkB += checkA
                checkB &= 0xFF
            if checkA != fileHeader[-2] or checkB != fileHeader[-1]:
                print("Invalid checksum on file header of:",fileName)
                return
            f.read(numBytesToData)
            data = f.read()
            byteLines = [np.array(np.frombuffer(data[i:i+lineLength],dtype=np.uint8).tolist()) for i in range(0, len(data), lineLength)]

    end = time.time()
    print("Time reading and converting file",end-start)

    #empty dict for tag IDs
    tags: dict[int, dict[str, list]] = {}

    start = time.time()

    skipped = []

    tagIDidx = fileName.lower().find("tag")
    loggerTagID = 0
    uhfTagID = 0
    if tagIDidx != -1:
        loggerTagID = int(fileName[tagIDidx+3:tagIDidx+8])

    for lineNum, line in enumerate(byteLines):
        #tag uhf tag ID from contact lines if configured to
        if USE_TAG_CONTACT_ID and line[0] == 0xFD:
            length = line[1] + (line[2]<<8)
            uhfTagID = line[length-15] + (line[length-14]<<8) + (line[length-13]<<16) + (line[length-12]<<24)

        #skip old type lines and debug/blank lines
        if line[0] < 0x10  or (line[0] & 0xF0) == 0xF0:
            continue

        #Add offset so line numbers match line numbers in dat file
        lineNum += LINE_OFFSET

        #extract data type and UHF flag from common header
        dataType = line[0] & 0xFE
        uhfType = line[0] & 0x1

        #extract length from common header
        length = line[1] + ((line[2]&0x0F)<<8)
        #lineInfo = line[2]&0xF0

        #extract tag ID if applicable from common header
        tagID = loggerTagID
        dataStart = 3
        if uhfType == 1:
            lineTagID = line[3] + (line[4]<<8)
            if USE_TAG_CONTACT_ID:
                if uhfTagID & 0xFFFF != lineTagID:
                    print("Skipping line",lineNum,"due to uhf tag ID missmatch")
                    skipped.append((0, lineNum))
                    continue
            else:
                uhfTagID = lineTagID
            tagID = uhfTagID
            dataStart = 5

        #create entry for tag ID if needed
        if tagID not in tags.keys():
            tags[tagID] = {}

        #if datatype not known, add line to list of unknowns and skip
        if dataType not in HEADERS.keys():
            if "Unknown" not in tags[tagID].keys():
                tags[tagID]["Unknown"] = []
            tags[tagID]["Unknown"].append(line)
            print("Skipping line",lineNum,"due to unknown data type",dataType)
            skipped.append((tagID, lineNum))
            continue
        
        #get handler function from data type byte
        dataTypeHandler = HEADERS[dataType]

        #slice data and common header to be passed
        data = line[dataStart:length]
        commonHeader = line[:dataStart]
        
        #pass data, header and line num to handler function
        try:
            parsedDataTypes = dataTypeHandler(data, commonHeader, lineNum, False)
        except ValueError as e:
            print("Skipping line",lineNum,"due to ValueError:")
            print(e)
            skipped.append((tagID, lineNum))
            continue
        except IndexError as e:
            print("Skipping line",lineNum,"due to IndexError")
            skipped.append((tagID, lineNum))
            continue
        except KeyError as e:
            print("Skipping line",lineNum,"due to KeyError")
            skipped.append((tagID, lineNum))
            continue
        
        #unpack returned data
        for dataTypeStr, parsedData in parsedDataTypes.items():
            if dataTypeStr not in tags[tagID].keys():
                tags[tagID][dataTypeStr] = []
            tags[tagID][dataTypeStr].extend(parsedData)

    if(len(skipped)>0):
        print("Skipped lines (tagID, lineNum):",skipped)

    end = time.time()
    print("Time parsing lines",end-start)
    start = time.time()
    #generate output files for each tag for each data type
    for tagID, tagData in tags.items():
        for dataType, obsArr in tagData.items():
            tagIDfileStr = ""
            if tagID != loggerTagID:
                tagIDfileStr = f"_Tag{tagID}" if tagID <= 0xFFFF else f"_Tag{tagID:X}"

            #dont make CSV for unknown data types
            if dataType == "Unknown" or dataType == "Unknown_M":
                with open(splitext(fileName)[0]+tagIDfileStr+"_"+dataType+".txt","w") as f:
                    f.write("\n".join([" ".join(["%02X" % byte for byte in line]) for line in obsArr]))
                continue

            df = pd.DataFrame(obsArr)

            if ATTACH_ID:
                df["tagID"] = tagID

            outputFileName = splitext(fileName)[0]+tagIDfileStr+"_"+dataType

            if USE_PICKLE:
                df.to_pickle(outputFileName+".pkl")
            else:
                if "datetime" in df.columns:
                    df.insert(loc=df.columns.get_loc("datetime")+1,column="time",value=df["datetime"].dt.round("1s"))
                    df["time"] = df["time"].dt.time
                    df.insert(loc=df.columns.get_loc("datetime")+1,column="date",value=df["datetime"].dt.date)
                df.to_csv(outputFileName+".csv",index=False)

    end = time.time()
    print("Time writing output files",end-start)
    print()

args = sys.argv[1:]

passedFiles = []
passedArgs = []
for arg in args:
    if arg.startswith("-"):
        passedArgs.append(arg.strip("-").lower())
    else:
        passedFiles.append(arg)

if "enc" in passedArgs:
    UNSCRAMBLE = True
    passedArgs.remove("enc")

if "id" in passedArgs:
    ATTACH_ID = True
    passedArgs.remove("id")

if "pkl" in passedArgs:
    USE_PICKLE = True
    passedArgs.remove("pkl")

if "ttf1" in passedArgs:
    setSetting("DIV_TTF",1)
    passedArgs.remove("ttf1")

if "contact" in passedArgs:
    USE_TAG_CONTACT_ID = True
    passedArgs.remove("contact")

if len(passedArgs) > 0:
    print("Unrecongised arguments:",passedArgs)
    exit(1)

#if CLI given take arguments as list of files
if len(passedFiles) > 0:
    wantedFiles = passedFiles
#no command line args given, auto select all dat files in current directory
else:
    #Every file name in current directory that starts with "Obs" and ends with ".dat"
    wantedFiles = [ROOT + f for f in listdir(ROOT) if isfile(join(ROOT, f)) and (f.endswith(".dat") or ".ptd" in f)]

for fileName in wantedFiles:
    #only produce a combined file if there are more than 1 dat files
    parseDatFile(fileName)
