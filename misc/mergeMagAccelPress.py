import numpy as np
import pandas as pd
import sys
import os.path
from os import listdir
from os.path import isfile, join, splitext

ROOT = "./"

def merge(baseName : str):
    accelFile = baseName+"_Accel.pkl"
    magFile = baseName+"_Magnetometer.pkl"
    pressFile = baseName+"_Differential_Pressure.pkl"
    if not os.path.isfile(pressFile):
        pressFile = baseName+"_Pressure_Immersion.pkl"
    mergedFile = baseName+"_merged.csv"

    if not os.path.isfile(accelFile) or not os.path.isfile(magFile) or not os.path.isfile(pressFile):
        print(f"Couldn't find accel, mag, or press file from passed base name: {baseName}")
        print("Ensure dat file was parsed using -pkl argument")
        return

    accelDF = pd.read_pickle(accelFile)
    magDF = pd.read_pickle(magFile)
    pressDF = pd.read_pickle(pressFile)

    print("Found accel, mag, and pressure files with base name:")
    print(baseName)
    print("Merging...")

    accelDF.rename(columns={"X":"accX", "Y":"accY", "Z":"accZ"}, inplace=True)

    accelDF.drop(columns=["line", "validation", "mag"], inplace=True)

    accelTimes = accelDF["datetime"].to_numpy()
    # Stable sort so matching stays correct even if the accel times are not in order
    accelOrder = np.argsort(accelTimes, kind="stable")
    sortedAccelTimes = accelTimes[accelOrder]

    def nearestAccelIndex(times):
        i = np.searchsorted(sortedAccelTimes, times, side="left")
        i = np.clip(i, 1, len(sortedAccelTimes) - 1)
        # Step back to the first of any repeated timestamps, as idxmin picks the first match
        earlier = np.searchsorted(sortedAccelTimes, sortedAccelTimes[i - 1], side="left")
        # On a tie take the earlier accel sample, as idxmin did
        useEarlier = (times - sortedAccelTimes[i - 1]) <= (sortedAccelTimes[i] - times)
        return accelDF.index[accelOrder[np.where(useEarlier, earlier, i)]]

    def mergeOntoAccel(accelDF, srcDF, srcCols, destCols):
        values = pd.DataFrame(srcDF[srcCols].to_numpy(),
                            index=nearestAccelIndex(srcDF["datetime"].to_numpy()),
                            columns=destCols)
        # Several samples can share a nearest accel row; the last one wins, as before
        values = values[~values.index.duplicated(keep="last")]
        return accelDF.join(values)

    accelDF = mergeOntoAccel(accelDF, magDF, ["X","Y","Z"], ["magX","magY","magZ"])
    accelDF = mergeOntoAccel(accelDF, pressDF, ["pressure"], ["pressure"])

    accelDF.to_csv(mergedFile,index=False)

    print("Complete, generated merged file:")
    print(mergedFile)
    print()

args = sys.argv[1:]

#if CLI given take arguments as list of files
if len(args) > 0:
    wantedFiles = args
#no command line args given, auto select all dat files in current directory
else:
    #Every file name in current directory that ends with ".dat"
    wantedFiles = [ROOT + f for f in listdir(ROOT) if isfile(join(ROOT, f)) and ".dat" in f]

for fileName in wantedFiles:
    #only produce a combined file if there are more than 1 dat files
    merge(splitext(fileName)[0])