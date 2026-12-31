function matlab_reference(references, given, answer)
% What the original HAPPE 1.0 and BEAPP functions give for the signals of tests/test_matlab.py.
%
%   python tests/test_matlab.py --write signals.mat
%   matlab -batch "matlab_reference('folder', 'signals.mat', 'tests/data/matlab_reference.json')"
%
% references: a folder with HAPPE 1.0 as downloaded, in happe-v1. Nothing in it is changed; EEGLAB writes its
% options to eeg_options.m in your user folder. BEAPP's spectrum is a call of MATLAB's own pmtm.
% Needs the Signal Processing, Wavelet, Optimization and Statistics toolboxes.
happe = [references '/happe-v1/'];
eeglab = [happe 'Packages/eeglab14_0_0b/'];
addpath([happe 'scripts'], eeglab, genpath([eeglab 'functions']));
rmpath(genpath([eeglab 'functions/octavefunc']));
plugins = dir([eeglab 'plugins']);
for k = 3:numel(plugins)
    if ~strncmp(plugins(k).name, 'fieldtrip', 9), addpath([eeglab 'plugins/' plugins(k).name]); end
end
c = load(given);
o = struct();

% bad channels: twice, as HAPPE does
whole = dataset(c.x, c.fs, c.names, c.xyz);
EEG = whole;
for k = 1:2
    before = {EEG.chanlocs.labels};
    EEG = pop_rejchan(EEG, 'elec', 1:EEG.nbchan, 'threshold', [-3 3], 'norm', 'on', 'measure', 'spec', ...
                      'freqrange', [1 125]);
    o.rounds{k} = setdiff(before, {EEG.chanlocs.labels}, 'stable');
end

% the wavelet part of three components: the loop of wICA.m
n = 5000;
part = zeros(3, n);
for k = 1:3
    padded = [c.sources(k, 1:n) zeros(1, mod(-n, 32))];
    [threshold, kind] = ddencmp('den', 'wv', padded);
    back = iswt(wthresh(swt(padded, 5, 'coif5'), kind, threshold), 'coif5');
    part(k, :) = back(1:n);
    o.threshold(k) = threshold;
end
o.part = part(:, 1:50:end);

% MARA
EEG = dataset(c.maps * c.sources, c.mfs, c.mnames, c.mxyz);
EEG.icawinv = c.maps;
EEG.icaweights = pinv(c.maps);
EEG.icasphere = eye(size(c.maps, 1));
EEG.icachansind = 1:size(c.maps, 1);
EEG.icaact = c.sources;
[~, info] = MARA(EEG);
o.mara = info.posterior_artefactprob;

% channels unlike the others inside ten trials of 1000 samples: FASTER, with HAPPE's settings
trials = reshape(whole.data(:, 1:10000), size(whole.data, 1), 1000, 10);
EEG = whole;
EEG.data = trials; EEG.trials = 10; EEG.pnts = 1000;
settings.measure = [1 1 1 1];
settings.z = [3 3 3 3];
for k = 1:10
    o.cells(k, :) = min_z(single_epoch_channel_properties(EEG, k, 1:size(trials, 1)), settings)';
end

% the spectrum: `eigen` is what GIOVA computes, the last is what BEAPP calls
for k = 1:3
    x = trials(1, :, k)' - mean(trials(1, :, k));
    o.eigen(k, :) = pmtm(x, 2, 1000, c.fs, 'eigen')';
    [power, o.f] = pmtm(x, 2, 1000, c.fs);
    o.adaptive(k, :) = power';
end

file = fopen(answer, 'w');
fwrite(file, jsonencode(o));
fclose(file);
end


function EEG = dataset(x, fs, names, places)
% An EEGLAB dataset in double precision; places: x to the right, y to the front, z up.
pop_editoptions('option_single', 0, 'option_computeica', 1);
EEG = eeg_emptyset;
EEG.data = double(x); EEG.srate = double(fs); EEG.trials = 1; EEG.xmin = 0;
[EEG.nbchan, EEG.pnts] = size(x);
for k = 1:EEG.nbchan
    EEG.chanlocs(k).labels = names{k};
    EEG.chanlocs(k).X = places(k, 2);
    EEG.chanlocs(k).Y = -places(k, 1);
    EEG.chanlocs(k).Z = places(k, 3);
end
EEG.chanlocs = convertlocs(EEG.chanlocs, 'cart2all');
EEG = eeg_checkset(EEG);
end
