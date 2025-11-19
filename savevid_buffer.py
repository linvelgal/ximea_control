"""
This script is supposed to be run from folder v3 in the api python folders.
It contains the functions needed to be run in loop.

NOTES: functions read_netcdf and standardise_netcdf have been removed as they 
        referred to old format of the netcdf files. They can still be found
        in the old repository: gitMarconi
"""
from ximea import xiapi  # this has been tested to work from the new directory
from tkinter import messagebox
from datetime import datetime
from time import sleep
from tqdm import tqdm
import tkinter as tk
import netCDF4 as nc
import numpy as np
import shutil
import time
import os

def open_camera():
    cam = xiapi.Camera(dev_id=0) #create instance for cameras

    #start communication
    print('Opening camera...')
    cam.open_device()

    return cam


def close_camera(cam):
    #stop communication
    cam.close_device()


def runcamera(cam, fps = 1000, exp = 100, gainanalog = 0, gaindig = 0, ttot = 3, apert = 4.2,
              flag_software = True, verbose=True):
    # --- Settings
    # if acquisition on, stop it to change parameters
    if cam.get_acquisition_status() == 'XI_ON':
        cam.stop_acquisition()
    # cam.set_exposure(cam.get_exposure_minimum())
    cam.set_exposure(exp)
    # cam.get_acq_timing_mode()
    cam.set_acq_timing_mode('XI_ACQ_TIMING_MODE_FRAME_RATE_LIMIT')
    cam.set_framerate(fps)
    cam.set_gain_selector('XI_GAIN_SELECTOR_DIGITAL_ALL')
    cam.set_gain(gaindig)
    realdiggain = cam.get_gain()
    cam.set_gain_selector('XI_GAIN_SELECTOR_ANALOG_ALL')
    cam.set_gain(gainanalog)
    if verbose:
        print('Camera exposure: {} us'.format(cam.get_exposure()))
        print('Camera frame rate: {} fps'.format(cam.get_framerate()))
        print('Camera analog gain: {} dB'.format(cam.get_gain()))
        print('Camera digital gain: {} dB'.format(realdiggain))
    realanaloggain = cam.get_gain()
    cam.enable_lens_mode()
    cam.set_lens_aperture_value(apert)

    # --- Trigger
    #set trigger mode for burst and set burst to same size ax max queue
    if flag_software:
        cam.set_trigger_source('XI_TRG_SOFTWARE')
        cam.set_trigger_selector('XI_TRG_SEL_FRAME_BURST_START')
    else:
        if verbose:
            print('Former trigger source was: ',cam.get_trigger_source())# get actual trigger mode
        cam.set_gpi_selector('XI_GPI_PORT1')# select which GPI want to set
        cam.set_gpi_mode('XI_GPI_TRIGGER')# set mode for selected GPI
        cam.set_trigger_source('XI_TRG_EDGE_RISING')# set type of trigger
        cam.set_trigger_selector('XI_TRG_SEL_FRAME_BURST_START')
        if verbose:
            print('Current trigger source is: ',cam.get_trigger_source())# get current trigger mode

    # --- Buffer
    cam.set_acq_buffer_size_unit(1024) # Units are kiB
    max_acq_buffer = cam.get_acq_buffer_size_maximum()     # maximum in API is 2147483647, unit can be set with set_acq_buffer_size_unit()
    ### Define size of acq buffer according to available resources in your configuration! ###
    ### increase K till Memory alloc error appears (depending on system)                  ###

    # What we do is use fps and ttot to find out the number of frames we need
    # to record, and then allocate memory accordingly
    nframes = fps * ttot # the buffer should be this
    # how much memory nframes correspond to?
    cam.set_acq_buffer_size(max_acq_buffer)
    max_queue = cam.get_buffers_queue_size_maximum()
    totalsize = nframes * max_acq_buffer / max_queue # this is the size of our nframes
    k = totalsize / max_acq_buffer
    # K = 0.002  # XX GiB
    set_acq_buffer = int(k * max_acq_buffer)
    cam.set_acq_buffer_size(set_acq_buffer)
    if verbose:
        print('Set acq buffer: {} Gib.' .format(set_acq_buffer/1024**2))

    new_max_queue = cam.get_buffers_queue_size_maximum()
    cam.set_buffers_queue_size(new_max_queue)
    if verbose:
        print('Used queue: {} images.' .format(new_max_queue))
    cam.set_acq_frame_burst_count(new_max_queue)

    #start data acquisition
    print('Starting data acquisition...\n')
    cam.start_acquisition()

    print('Waiting for trigger...')
    if flag_software:
        input("Press Enter to start capture...")
        cam.set_trigger_software(1)

    # if 'frames' in locals():
    #     del frames
    #     print('frames' in locals())
    frames = np.empty((cam.get_height(),cam.get_width(),cam.get_buffers_queue_size()),dtype=int) #allocate memory
    times = np.empty((cam.get_buffers_queue_size()),dtype=int)
    img = xiapi.Image() #create instance of Image to store image data and metadata
    
    gotvideo = False
    while not gotvideo:
        try:
            for ii in tqdm(range(new_max_queue)):
                cam.get_image(img, timeout=int(1000*3.6e3*10))     # get data and pass them from camera to img. Timeout in ms.
                data_np = img.get_image_data_numpy()
        
                frames[:,:,ii] = data_np
                times[ii] = img.tsSec*1e6+img.tsUSec
                
            gotvideo = True
        except Exception:
            print('Timeout has been reached. Reentering loop')
        # #print image data and metadata
        # if verbose:
        #     print('Image {} received, number from cam {}, time {}.' .format(ii,img.nframe,img.tsSec*1e6+img.tsUSec))

    #stop data acquisition
    print('\nStopping acquisition...')
    cam.stop_acquisition()

    return frames, times, realanaloggain, realdiggain


def save_netcdf(frames, time, fps, exposure, usedanaloggain, useddiggain, shot, RFILD):
    folderpath = '/fild-data/XIMEAshotfiles/'
    remotepath = '/FILD1_remote_store/'
    fname = folderpath + 'xfx'+ str(shot).zfill(6)+'.nc' #shotfile name must include diagnostic tag and 6 digits-shot number
    dtime = datetime.now()
    strname = dtime.strftime('%Y-%m-%d-%H%M%S')
    strfname = folderpath+strname+'.nc'
    ans = 'yes' # by default, ans is yes. If the file exists and we don't want
              # to overwrite, it will change to no
    if shot < 0: # test shot
        finalpath = strfname
        print('Writing file, this might take a while')
        ncfile = nc.Dataset(strfname, 'w')
        ncfile.title_test = 'Data from test shot on '+strname
        write_netcdf(ncfile, frames, time, fps, exposure, 
                    usedanaloggain, useddiggain, RFILD, shot)
        print('File written in '+strfname)
        try:
            shutil.copy(strfname,remotepath)
            print('File copied to '+remotepath)
        except:
            print('It was not possible to copy to '+remotepath)
    else: # real shot
        if os.path.exists(fname):
            try:
                root = tk.Tk()
                root.withdraw()
                ans = messagebox.askquestion('File overwrite confirmation', 'The file already exists. This migth cause an error. Are you sure you want to overwrite?')
            except:
                print('The file already exists. This migth cause an error.')
                ans = input('Are you sure you want to overwrite? (yes/no)')
        if ans == 'yes': # because the file does not exist yet, or it does bu we want to overwrite
            finalpath = fname
            print('Writing file, this might take a while')
            ncfile = nc.Dataset(fname, 'w')
            # ncfile.title = 'Data from shot '+str(shot)
            # ncfile.subtitle = 'Shot recorded on '+strname
            write_netcdf(ncfile, frames, time, fps, exposure, 
                        usedanaloggain, useddiggain, RFILD, shot)      
            print('File written in '+fname)
            try:
                shutil.copy(fname,remotepath)
                print('File copied to '+remotepath)
            except:
                print('It was not possible to copy to '+remotepath)
        elif ans == 'no':
            ans2 = input('Do you still want to save the file? (y/n)')
            if ans2 == 'y':
                #fname = '/fild-data/XIMEAshotfiles/'+str(shot)+'v2.nc'
                fname = folderpath+str(shot)+'_'+strname+'.nc'
                finalpath = fname
                print('Writing file, this might take a while')
                ncfile = nc.Dataset(fname, 'w')
                ncfile.title = 'Be careful with this file. Data might be from shot '+str(shot)
                ncfile.subtitle = 'Shot recorded on '+strname
                write_netcdf(ncfile, frames, time, fps, exposure, 
                            usedanaloggain, useddiggain, RFILD, shot)      
                print('File written in '+fname)      
            elif ans2 == 'n':
                print('File will not be saved')
    return finalpath


def write_netcdf(ncfile, frames, time, fps, exposure, 
                usedanaloggain, useddiggain, RFILD, shot):
        
    # --- Write standard format
    # Root group
    dtime = datetime.now()
    date = dtime.strftime('%Y-%m-%d')
    hour = dtime.strftime('%H:%M:%S')
    ncfile.title = 'FILD CMOS raw data'
    ncfile.date = date
    ncfile.time = hour
    setattr(ncfile, "class", "raw data")
    ncfile.shot = shot
    ncfile.Conventions = 'Fusion-1.1, MAST-2.0'
    ncfile.status  = 0 # Flag to state whether something is wrong in the data: 
    # Defined either by RO for RAW data or by the analysis code for Analysed data. 
    # 1 for good, 0 for not good, -1 for something is wrong
    # Here, we set it to 0 because it will be updated at the end of the file to 1,
    # provided we get there (which would mean the data has been correctly written)
    ncfile.comment = 'CMOS camera, recording at up to 2kHz - velocity-space measurements of FILD'

    # Complex types, required by UDA
    complex_float = np.dtype([('real',np.float32),('imaginary',np.float32)])
    complex_double = np.dtype([('real',np.float64),('imaginary',np.float64)])
    ncfile.createCompoundType(complex_float,"complex")
    ncfile.createCompoundType(complex_double,"dcomplex")

    # Device group -> contains all the camera parameters as variables
    gr1 = ncfile.createGroup('devices')
    gr1.type = 'CMOS'
    gr1.createDimension('scalar', 1) # to give a dimension to all these parameters
    # write all the variables in the device group
    fpsdat = gr1.createVariable('fps', 'i', ('scalar'))
    fpsdat[:] = fps
    fpsdat.units = ''
    fpsdat.title = 'Frames per second'
    expdat = gr1.createVariable('exposure', 'i', ('scalar'))
    expdat[:] = exposure
    expdat.units = 'us'
    expdat.title = 'Exposure'
    gaindat = gr1.createVariable('analoggain', 'f', ('scalar'))
    gaindat[:] = usedanaloggain
    gaindat.units = 'dB'
    gaindat.title = 'Analog gain'
    gaindat = gr1.createVariable('diggain', 'f', ('scalar'))
    gaindat[:] = useddiggain
    gaindat.units = 'dB'
    gaindat.title = 'Digital gain'
    RFILDdat = gr1.createVariable('RFILD', 'f', ('scalar'))
    RFILDdat[:] = RFILD
    RFILDdat.units = 'm'
    RFILDdat.title = 'FILD radial position'

    # XFX group -> it has the actual data from the video
    nheight, nwidth , nt = frames.shape
    gr2 = ncfile.createGroup('xfx')
    gr2.createDimension('time', nt) # Do not confuse the dimension time with the variable time
    gr2.createDimension('height', nheight)
    gr2.createDimension('width', nwidth)
    t = gr2.createVariable('time', 'd', ('time'), zlib=True)
    # here, the first "time" is the variable and the second one the dimension
    # they need to be called the same for UDA purposes
    t[:] = time
    setattr(t, "class", "time")
    setattr(t, "units", "us")
    setattr(t, "label", "Time array")
    setattr(t, "title", "Time array")
    video = gr2.createVariable('video', 'i', ('height','width','time'), zlib=True)
    video[:] = frames
    video.title = 'Video 2D array'

    ncfile.status  = 1 # Either Raw data not checked by RO or Analysed data quality unknown 
    
    ncfile.close()


def sizeof_fmt(num, suffix='B'):
    ''' by Fred Cirera,  https://stackoverflow.com/a/1094933/1870254, modified'''
    for unit in ['','Ki','Mi','Gi','Ti','Pi','Ei','Zi']:
        if abs(num) < 1024.0:
            return "%3.1f %s%s" % (num, unit, suffix)
        num /= 1024.0
    return "%.1f %s%s" % (num, 'Yi', suffix)
def check_memory_usage():
    import sys

    for name, size in sorted(((name, sys.getsizeof(value)) for name, value in locals().items()),
                             key= lambda x: -x[1])[:10]:
        print("{:>30}: {:>8}".format(name, sizeof_fmt(size)))
