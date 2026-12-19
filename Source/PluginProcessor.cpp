#include "PluginProcessor.h"
#include "PluginEditor.h"

static const int MAX_DELAY_SAMPLES = 192000; // 2 seconds at 96kHz

juce::AudioProcessorValueTreeState::ParameterLayout VstAiDemoAudioProcessor::createParameterLayout()
{
    juce::AudioProcessorValueTreeState::ParameterLayout layout;

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "delayTime", "Delay Time",
        juce::NormalisableRange<float>(1.0f, 2000.0f, 1.0f), 500.0f,
        juce::AudioParameterFloatAttributes().withLabel("ms")));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "delayFeedback", "Delay Feedback",
        juce::NormalisableRange<float>(0.0f, 100.0f, 0.1f), 30.0f,
        juce::AudioParameterFloatAttributes().withLabel("%")));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "delayMix", "Delay Mix",
        juce::NormalisableRange<float>(0.0f, 100.0f, 0.1f), 50.0f,
        juce::AudioParameterFloatAttributes().withLabel("%")));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "reverbSize", "Reverb Size",
        juce::NormalisableRange<float>(0.0f, 100.0f, 0.1f), 50.0f,
        juce::AudioParameterFloatAttributes().withLabel("%")));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "reverbDamping", "Reverb Damping",
        juce::NormalisableRange<float>(0.0f, 100.0f, 0.1f), 30.0f,
        juce::AudioParameterFloatAttributes().withLabel("%")));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "reverbMix", "Reverb Mix",
        juce::NormalisableRange<float>(0.0f, 100.0f, 0.1f), 50.0f,
        juce::AudioParameterFloatAttributes().withLabel("%")));

    return layout;
}

VstAiDemoAudioProcessor::VstAiDemoAudioProcessor()
    : AudioProcessor(BusesProperties()
          .withInput("Input",  juce::AudioChannelSet::stereo(), true)
          .withOutput("Output", juce::AudioChannelSet::stereo(), true)),
      apvts(*this, nullptr, "PARAMETERS", createParameterLayout())
{
    delayLineL.setMaximumDelayInSamples(MAX_DELAY_SAMPLES);
    delayLineR.setMaximumDelayInSamples(MAX_DELAY_SAMPLES);
}

void VstAiDemoAudioProcessor::prepareToPlay(double sampleRate, int samplesPerBlock)
{
    currentSampleRate = sampleRate;

    juce::dsp::ProcessSpec spec;
    spec.sampleRate       = sampleRate;
    spec.maximumBlockSize = (juce::uint32) samplesPerBlock;
    spec.numChannels      = 1;

    delayLineL.prepare(spec);
    delayLineR.prepare(spec);

    reverb.setSampleRate(sampleRate);
    reverb.reset();
}

void VstAiDemoAudioProcessor::releaseResources()
{
    reverb.reset();
}

bool VstAiDemoAudioProcessor::isBusesLayoutSupported(const BusesLayout& layouts) const
{
    const auto input  = layouts.getMainInputChannelSet();
    const auto output = layouts.getMainOutputChannelSet();
    return input == output &&
           (output == juce::AudioChannelSet::mono() ||
            output == juce::AudioChannelSet::stereo());
}

void VstAiDemoAudioProcessor::processBlock(juce::AudioBuffer<float>& buffer,
                                            juce::MidiBuffer& midiMessages)
{
    juce::ScopedNoDenormals noDenormals;
    juce::ignoreUnused(midiMessages);

    const int numSamples  = buffer.getNumSamples();
    const int numChannels = buffer.getNumChannels();

    // Read parameters
    const float delayTimeMs = apvts.getRawParameterValue("delayTime")->load();
    const float feedback    = apvts.getRawParameterValue("delayFeedback")->load() * 0.01f;
    const float delayMix    = apvts.getRawParameterValue("delayMix")->load()      * 0.01f;
    const float reverbSize  = apvts.getRawParameterValue("reverbSize")->load()    * 0.01f;
    const float reverbDamp  = apvts.getRawParameterValue("reverbDamping")->load() * 0.01f;
    const float reverbMix   = apvts.getRawParameterValue("reverbMix")->load()     * 0.01f;

    // Update reverb parameters
    juce::Reverb::Parameters reverbParams;
    reverbParams.roomSize   = reverbSize;
    reverbParams.damping    = reverbDamp;
    reverbParams.wetLevel   = reverbMix;
    reverbParams.dryLevel   = 1.0f - reverbMix;
    reverbParams.width      = 1.0f;
    reverbParams.freezeMode = 0.0f;
    reverb.setParameters(reverbParams);

    // Delay time in samples, clamped safely
    const float delayInSamples = (delayTimeMs / 1000.0f) * (float) currentSampleRate;
    const float clampedDelay   = juce::jlimit(1.0f, (float)(MAX_DELAY_SAMPLES - 2), delayInSamples);

    // --- Apply Delay ---
    if (numChannels >= 2)
    {
        float* leftData  = buffer.getWritePointer(0);
        float* rightData = buffer.getWritePointer(1);

        for (int i = 0; i < numSamples; ++i)
        {
            // Left channel
            const float delayedL = delayLineL.popSample(0, clampedDelay, true);
            const float inL      = leftData[i];
            delayLineL.pushSample(0, inL + delayedL * feedback);
            leftData[i] = inL * (1.0f - delayMix) + delayedL * delayMix;

            // Right channel
            const float delayedR = delayLineR.popSample(0, clampedDelay, true);
            const float inR      = rightData[i];
            delayLineR.pushSample(0, inR + delayedR * feedback);
            rightData[i] = inR * (1.0f - delayMix) + delayedR * delayMix;
        }

        // --- Apply Reverb (stereo) ---
        reverb.processStereo(leftData, rightData, numSamples);
    }
    else if (numChannels == 1)
    {
        float* monoData = buffer.getWritePointer(0);

        for (int i = 0; i < numSamples; ++i)
        {
            const float delayed = delayLineL.popSample(0, clampedDelay, true);
            const float in      = monoData[i];
            delayLineL.pushSample(0, in + delayed * feedback);
            monoData[i] = in * (1.0f - delayMix) + delayed * delayMix;
        }

        // --- Apply Reverb (mono) ---
        reverb.processMono(monoData, numSamples);
    }
}

juce::AudioProcessorEditor* VstAiDemoAudioProcessor::createEditor()
{
    return new VstAiDemoAudioProcessorEditor(*this);
}

void VstAiDemoAudioProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    auto state = apvts.copyState();
    std::unique_ptr<juce::XmlElement> xml(state.createXml());
    copyXmlToBinary(*xml, destData);
}

void VstAiDemoAudioProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    std::unique_ptr<juce::XmlElement> xmlState(getXmlFromBinary(data, sizeInBytes));
    if (xmlState != nullptr)
        if (xmlState->hasTagName(apvts.state.getType()))
            apvts.replaceState(juce::ValueTree::fromXml(*xmlState));
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new VstAiDemoAudioProcessor();
}
